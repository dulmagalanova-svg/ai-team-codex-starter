import json
import inspect
import logging
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.multitenant import MultiUserRuntime, UserStore
from src.telegram import Update


class FakeTelegram:
    def __init__(self, updates):
        self.updates = updates
        self.sent = []
        self.sent_documents = []
        self.next_offset = 0

    def poll(self, offset):
        self.next_offset = max([item.update_id for item in self.updates], default=offset - 1) + 1
        return self.updates

    def send(self, text, chat_id=None):
        self.sent.append((chat_id, text))

    def send_document(self, path, caption="", chat_id=None):
        self.sent_documents.append((chat_id, Path(path), caption))

    def download_voice(self, file_id, destination):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"voice")

    def download_document(self, file_id, destination):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"document")

    def download_photo(self, file_id, destination):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"photo")


class RecordingCodex:
    def __init__(self, workspace):
        self.workspace = Path(workspace)
        self.calls = []

    def ask(self, text, history):
        self.calls.append((text, list(history)))
        return f"Черновик для {self.workspace.parent.name}"


class CodexFactory:
    def __init__(self):
        self.runners = {}

    def __call__(self, workspace):
        key = Path(workspace).parent.name
        self.runners.setdefault(key, RecordingCodex(workspace))
        return self.runners[key]


class FakeTranscriber:
    def transcribe(self, path):
        return "голосовая заметка"


class ListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record.getMessage())


class MultiUserRuntimeTest(unittest.TestCase):
    def make_store(self, root):
        card = root / "AGENTS.md"
        card.write_text("Ты маркетолог. Создавай только черновики.", encoding="utf-8")
        return UserStore(
            root=root / "data",
            roles={101: "owner", 202: "admin"},
            agent_card=card,
        )

    def test_owner_and_admin_have_separate_history_and_workspaces(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = self.make_store(root)
            factory = CodexFactory()
            telegram = FakeTelegram([
                Update(1, 101, "Пост владельца", sender_id=101),
                Update(2, 202, "Пост администратора", sender_id=202),
            ])
            runtime = MultiUserRuntime(
                telegram=telegram,
                codex_factory=factory,
                user_store=store,
                offset_dir=root / "offset",
            )

            self.assertEqual(2, runtime.tick())
            self.assertEqual({"101", "202"}, set(factory.runners))
            owner_history = (root / "data/users/101/state/history.jsonl").read_text()
            admin_history = (root / "data/users/202/state/history.jsonl").read_text()
            self.assertIn("Пост владельца", owner_history)
            self.assertNotIn("Пост администратора", owner_history)
            self.assertIn("Пост администратора", admin_history)
            self.assertNotIn("Пост владельца", admin_history)

    def test_shared_style_skill_is_synced_without_mixing_user_workspaces(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            card = root / "AGENTS.md"
            card.write_text("Ты маркетолог.", encoding="utf-8")
            skills = root / "skills"
            skill = skills / "content-marketer"
            (skill / "references").mkdir(parents=True)
            (skill / "SKILL.md").write_text("---\nname: content-marketer\n---\n", encoding="utf-8")
            guide = skill / "references" / "style-guide.md"
            guide.write_text("версия 1", encoding="utf-8")
            self.assertIn("skills_source", inspect.signature(UserStore).parameters)
            store = UserStore(
                root=root / "data",
                roles={101: "owner", 202: "admin"},
                agent_card=card,
                skills_source=skills,
            )

            owner = store.context(101)
            admin = store.context(202)
            owner_skill = owner.workspace / ".agents/skills/content-marketer/references/style-guide.md"
            admin_skill = admin.workspace / ".agents/skills/content-marketer/references/style-guide.md"
            self.assertEqual("версия 1", owner_skill.read_text(encoding="utf-8"))
            self.assertEqual("версия 1", admin_skill.read_text(encoding="utf-8"))
            (owner.workspace / "private-note.txt").write_text("только owner", encoding="utf-8")
            self.assertFalse((admin.workspace / "private-note.txt").exists())
            rogue = owner.workspace / ".agents/skills/content-marketer/rogue.md"
            rogue.write_text("не доверенный файл", encoding="utf-8")
            rogue_skill = owner.workspace / ".agents/skills/untrusted-skill"
            rogue_skill.mkdir()
            (rogue_skill / "SKILL.md").write_text("не доверенный навык", encoding="utf-8")

            guide.write_text("версия 2", encoding="utf-8")
            store.context(101)
            self.assertEqual("версия 2", owner_skill.read_text(encoding="utf-8"))
            self.assertEqual("версия 1", admin_skill.read_text(encoding="utf-8"))
            self.assertFalse(rogue.exists())
            self.assertFalse(rogue_skill.exists())

    def test_symlinked_agents_directory_is_rejected_without_touching_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            card = root / "AGENTS.md"
            card.write_text("Ты маркетолог.", encoding="utf-8")
            skills = root / "skills/content-marketer"
            skills.mkdir(parents=True)
            (skills / "SKILL.md").write_text("---\nname: content-marketer\n---\n", encoding="utf-8")
            store = UserStore(
                root=root / "data",
                roles={101: "owner"},
                agent_card=card,
                skills_source=root / "skills",
            )
            workspace = root / "data/users/101/workspace"
            workspace.mkdir(parents=True)
            outside = root / "outside"
            outside.mkdir()
            marker = outside / "must-stay.txt"
            marker.write_text("не трогать", encoding="utf-8")
            (workspace / ".agents").symlink_to(outside, target_is_directory=True)

            with self.assertRaises(RuntimeError):
                store.context(101)

            self.assertEqual("не трогать", marker.read_text(encoding="utf-8"))

    def test_workspace_preparation_failure_advances_only_that_update(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            card = root / "AGENTS.md"
            card.write_text("Ты маркетолог.", encoding="utf-8")
            skills = root / "skills/content-marketer"
            skills.mkdir(parents=True)
            (skills / "SKILL.md").write_text("---\nname: content-marketer\n---\n", encoding="utf-8")
            store = UserStore(
                root=root / "data",
                roles={101: "owner"},
                agent_card=card,
                skills_source=root / "skills",
            )
            workspace = root / "data/users/101/workspace"
            workspace.mkdir(parents=True)
            outside = root / "outside"
            outside.mkdir()
            (workspace / ".agents").symlink_to(outside, target_is_directory=True)
            telegram = FakeTelegram([Update(1, 101, "Сделай пост", sender_id=101)])
            factory = CodexFactory()

            processed = MultiUserRuntime(
                telegram, factory, store, root / "offset"
            ).tick()

            self.assertEqual(1, processed)
            self.assertEqual("2", (root / "offset/telegram-offset.txt").read_text())
            self.assertEqual({}, factory.runners)
            self.assertIn("рабоч", telegram.sent[0][1].lower())

    def test_unauthorized_sender_is_denied_without_codex_or_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            factory = CodexFactory()
            telegram = FakeTelegram([
                Update(3, 303, "Чужое сообщение", sender_id=303, authorized=False)
            ])
            runtime = MultiUserRuntime(
                telegram, factory, self.make_store(root), root / "offset"
            )

            runtime.tick()

            self.assertEqual({}, factory.runners)
            self.assertIn("нет доступа", telegram.sent[0][1].lower())
            self.assertFalse((root / "data/users/303").exists())

    def test_help_new_and_start_do_not_call_model_and_new_clears_only_one_session(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = self.make_store(root)
            store.remember(101, "user", "старый контекст владельца")
            store.remember(202, "user", "контекст администратора")
            factory = CodexFactory()
            telegram = FakeTelegram([
                Update(4, 101, "/start", sender_id=101),
                Update(5, 101, "/help", sender_id=101),
                Update(6, 101, "/new", sender_id=101),
            ])

            MultiUserRuntime(telegram, factory, store, root / "offset").tick()

            self.assertEqual({}, factory.runners)
            self.assertEqual([], store.history(101))
            self.assertIn("контекст администратора", json.dumps(store.history(202), ensure_ascii=False))
            self.assertTrue(any("чернов" in text.lower() for _, text in telegram.sent))

    def test_photo_document_and_voice_are_saved_inside_current_user_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = self.make_store(root)
            factory = CodexFactory()
            telegram = FakeTelegram([
                Update(7, 101, "Изучи фото", photo_file_id="photo", sender_id=101),
                Update(
                    8, 202, "Прочитай файл", document_file_id="doc",
                    document_file_name="brief.pdf", document_file_size=8, sender_id=202,
                ),
                Update(9, 101, "", voice_file_id="voice", sender_id=101),
            ])

            MultiUserRuntime(
                telegram, factory, store, root / "offset", transcriber=FakeTranscriber()
            ).tick()

            self.assertTrue(list((root / "data/users/101/workspace/inbox").glob("*.jpg")))
            self.assertTrue(list((root / "data/users/202/workspace/inbox").glob("*.pdf")))
            self.assertFalse(list((root / "data/users/202/workspace/inbox").glob("*.jpg")))
            self.assertIn("голосовая заметка", json.dumps(store.history(101), ensure_ascii=False))

    def test_multiple_photos_are_kept_as_separate_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            telegram = FakeTelegram([
                Update(20, 101, "", photo_file_id="photo-1", sender_id=101),
                Update(21, 101, "", photo_file_id="photo-2", sender_id=101),
                Update(22, 101, "", photo_file_id="photo-3", sender_id=101),
            ])
            factory = CodexFactory()

            MultiUserRuntime(
                telegram,
                factory,
                self.make_store(root),
                root / "offset",
            ).tick()

            photos = list(
                (root / "data/users/101/workspace/inbox").glob("*.jpg")
            )
            self.assertEqual(3, len(photos))
            self.assertEqual(3, len({photo.name for photo in photos}))
            self.assertEqual({}, factory.runners)
            acknowledgements = [text for _chat, text in telegram.sent]
            self.assertTrue(any("Фото принято: 1" in text for text in acknowledgements))
            self.assertTrue(any("Фото принято: 2" in text for text in acknowledgements))
            self.assertTrue(any("Фото принято: 3" in text for text in acknowledgements))

    def test_owner_file_can_be_received_changed_and_returned_from_outbox(self):
        class FileEditingCodex:
            def __init__(self, workspace):
                self.workspace = Path(workspace)

            def ask(self, text, history):
                incoming = next((self.workspace / "inbox").glob("*.txt"))
                outbox = self.workspace / "outbox"
                outbox.mkdir(exist_ok=True)
                result = outbox / "edited-note.txt"
                result.write_text(
                    "ИСПРАВЛЕНО: " + incoming.read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                return "Файл исправлен.\n[[SEND_FILE:outbox/edited-note.txt]]"

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = self.make_store(root)
            telegram = FakeTelegram([
                Update(
                    11,
                    101,
                    "Исправь и верни файл",
                    document_file_id="doc",
                    document_file_name="note.txt",
                    document_file_size=8,
                    sender_id=101,
                )
            ])
            runtime = MultiUserRuntime(
                telegram,
                lambda workspace: FileEditingCodex(workspace),
                store,
                root / "offset",
            )

            self.assertEqual(1, runtime.tick())
            self.assertEqual(1, len(telegram.sent_documents))
            chat_id, returned, caption = telegram.sent_documents[0]
            self.assertEqual(101, chat_id)
            self.assertEqual("edited-note.txt", returned.name)
            self.assertEqual("ИСПРАВЛЕНО: document", returned.read_text(encoding="utf-8"))
            self.assertIn("Черновик", caption)

    def test_carousel_command_renders_and_sends_seven_png_slides(self):
        class CarouselCodex:
            def ask(self, text, history):
                slides = [
                    {
                        "title": f"Слайд {number}",
                        "body": f"Короткий проверяемый текст для слайда {number}.",
                    }
                    for number in range(1, 8)
                ]
                return (
                    "Готово: карусель на 7 слайдов и подпись к публикации.\n"
                    "[[CAROUSEL_PNG_JSON]]\n"
                    + json.dumps({"slides": slides}, ensure_ascii=False)
                    + "\n[[/CAROUSEL_PNG_JSON]]"
                )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            telegram = FakeTelegram(
                [Update(12, 101, "/carousel Почему считать прибыль", sender_id=101)]
            )
            runtime = MultiUserRuntime(
                telegram,
                lambda workspace: CarouselCodex(),
                self.make_store(root),
                root / "offset",
            )

            self.assertEqual(1, runtime.tick())
            self.assertEqual(7, len(telegram.sent_documents))
            messages = "\n".join(text for _chat, text in telegram.sent)
            self.assertIn("Собираю карусель", messages)
            self.assertNotIn("CAROUSEL_PNG_JSON", messages)
            for number, (chat_id, path, caption) in enumerate(
                telegram.sent_documents, 1
            ):
                self.assertEqual(101, chat_id)
                self.assertEqual(f"Слайд {number}/7", caption)
                self.assertEqual(f"slide-{number:02d}.png", path.name)
                with Image.open(path) as image:
                    self.assertEqual("PNG", image.format)
                    self.assertEqual((1080, 1350), image.size)

    def test_natural_language_carousel_request_also_renders_png(self):
        class CarouselCodex:
            def __init__(self):
                self.prompts = []

            def ask(self, text, history):
                self.prompts.append(text)
                slides = [
                    {"title": f"Слайд {number}", "body": "Короткий текст."}
                    for number in range(1, 8)
                ]
                return (
                    "Карусель готова.\n[[CAROUSEL_PNG_JSON]]\n"
                    + json.dumps({"slides": slides}, ensure_ascii=False)
                    + "\n[[/CAROUSEL_PNG_JSON]]"
                )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            codex = CarouselCodex()
            store = self.make_store(root)
            workspace = store.context(101).workspace
            Image.new("RGB", (900, 1200), (180, 90, 90)).save(
                workspace / "inbox/photo-one.jpg"
            )
            Image.new("RGB", (900, 1200), (90, 180, 90)).save(
                workspace / "inbox/photo-two.jpg"
            )
            telegram = FakeTelegram([
                Update(
                    14,
                    101,
                    "Сделай карусель по последним фотографиям и верни PNG-слайды",
                    sender_id=101,
                )
            ])
            MultiUserRuntime(
                telegram,
                lambda _workspace: codex,
                store,
                root / "offset",
            ).tick()

            self.assertEqual(7, len(telegram.sent_documents))
            self.assertIn("CAROUSEL_PNG_JSON", codex.prompts[0])
            self.assertIn("inbox/", codex.prompts[0])
            self.assertTrue(any("Собираю карусель" in text for _chat, text in telegram.sent))

    def test_ready_slide_text_bypasses_codex_and_renders_immediately(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            factory = CodexFactory()
            brief = "\n\n".join(
                f"Слайд {number}\nЗаголовок {number}\nГотовый текст {number}."
                for number in range(1, 8)
            )
            telegram = FakeTelegram([
                Update(30, 101, brief, sender_id=101)
            ])

            MultiUserRuntime(
                telegram,
                factory,
                self.make_store(root),
                root / "offset",
            ).tick()

            self.assertEqual({}, factory.runners)
            self.assertEqual(7, len(telegram.sent_documents))
            self.assertTrue(any("текст сохранён" in text.lower() for _chat, text in telegram.sent))

    def test_natural_cover_revision_sends_one_real_png(self):
        class CoverCodex:
            def ask(self, text, history):
                slide = {
                    "title": "Новый заголовок",
                    "body": "Текст обложки сохранён полностью.",
                }
                return (
                    "Обложка готова.\n[[CAROUSEL_PNG_JSON]]\n"
                    + json.dumps({"slides": [slide]}, ensure_ascii=False)
                    + "\n[[/CAROUSEL_PNG_JSON]]"
                )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            telegram = FakeTelegram([
                Update(
                    31,
                    101,
                    "Переделай только обложку и пришли одним PNG-файлом",
                    sender_id=101,
                )
            ])

            MultiUserRuntime(
                telegram,
                lambda _workspace: CoverCodex(),
                self.make_store(root),
                root / "offset",
            ).tick()

            self.assertEqual(1, len(telegram.sent_documents))
            self.assertEqual("Слайд 1/1", telegram.sent_documents[0][2])

    def test_invalid_carousel_metadata_never_leaks_into_telegram(self):
        class InvalidCarouselCodex:
            def ask(self, text, history):
                return (
                    "Текст карусели готов.\n"
                    "[[CAROUSEL_PNG_JSON]]\n{это не json}\n"
                    "[[/CAROUSEL_PNG_JSON]]"
                )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            telegram = FakeTelegram(
                [Update(13, 101, "/carousel Проверка", sender_id=101)]
            )
            MultiUserRuntime(
                telegram,
                lambda workspace: InvalidCarouselCodex(),
                self.make_store(root),
                root / "offset",
            ).tick()

            self.assertEqual([], telegram.sent_documents)
            messages = "\n".join(text for _chat, text in telegram.sent)
            self.assertNotIn("CAROUSEL_PNG_JSON", messages)
            self.assertNotIn("{это не json}", messages)
            self.assertIn("PNG не удалось собрать", messages)

    def test_logs_contain_event_metadata_but_not_private_message_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            handler = ListHandler()
            logger = logging.getLogger(f"test-agent-{id(self)}")
            logger.handlers = [handler]
            logger.setLevel(logging.INFO)
            telegram = FakeTelegram([
                Update(10, 101, "Очень личный текст", sender_id=101)
            ])

            MultiUserRuntime(
                telegram, CodexFactory(), self.make_store(root), root / "offset", logger=logger
            ).tick()

            joined = "\n".join(handler.records)
            self.assertIn("event=handled", joined)
            self.assertNotIn("Очень личный текст", joined)


if __name__ == "__main__":
    unittest.main()
