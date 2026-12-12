import tempfile
import unittest
from pathlib import Path

from src.multitenant import MultiUserRuntime, UserStore
from src.telegram import Update


class FakeTelegram:
    def __init__(self, updates):
        self.updates = updates
        self.sent = []
        self.next_offset = 0

    def poll(self, offset):
        self.next_offset = max((item.update_id for item in self.updates), default=offset - 1) + 1
        return self.updates

    def send(self, text, chat_id=None):
        self.sent.append((chat_id, text))

    def download_voice(self, _file_id, destination):
        Path(destination).write_bytes(b"voice")


class RecordingCodex:
    def __init__(self):
        self.calls = []

    def ask(self, text, history):
        self.calls.append((text, list(history)))
        return "Черновик готов"


class FixedTranscriber:
    def transcribe(self, _path):
        return "В голосовой я рассказал о прогулке с дочерью."


class ProfileCommandsTest(unittest.TestCase):
    def make_store(self, root):
        card = root / "AGENTS.md"
        card.write_text("Ты маркетолог. Создавай только черновики.", encoding="utf-8")
        return UserStore(
            root=root / "data",
            roles={101: "owner"},
            agent_card=card,
        )

    def run_updates(self, root, updates, transcriber=None):
        store = self.make_store(root)
        telegram = FakeTelegram(updates)
        codex = RecordingCodex()
        MultiUserRuntime(
            telegram,
            lambda _workspace: codex,
            store,
            root / "offset",
            transcriber=transcriber,
        ).tick()
        return store, telegram, codex

    def test_setup_questionnaire_saves_profile_without_calling_model(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            answers = [
                "Бизнес-консультант",
                "Владельцы малого бизнеса",
                "Диагностика и систематизация бизнеса",
                "Спокойный, прямой, разговорный",
                "Без клише и гарантий результата",
                "Предложить написать слово «диагностика»",
            ]
            updates = [Update(1, 101, "/setup", sender_id=101)]
            updates.extend(
                Update(index, 101, answer, sender_id=101)
                for index, answer in enumerate(answers, 2)
            )
            updates.append(Update(8, 101, "/profile", sender_id=101))

            store, telegram, codex = self.run_updates(root, updates)

            self.assertEqual([], codex.calls)
            profile = (
                store.context(101).workspace / "profile" / "brand-profile.md"
            ).read_text(encoding="utf-8")
            for answer in answers:
                self.assertIn(answer, profile)
            self.assertTrue(any("профиль сохранён" in text.lower() for _, text in telegram.sent))
            self.assertTrue(any("бизнес-консультант" in text.lower() for _, text in telegram.sent))

    def test_repeated_setup_restarts_questionnaire_without_old_answers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            updates = [
                Update(1, 101, "/setup", sender_id=101),
                Update(2, 101, "Старая роль", sender_id=101),
                Update(3, 101, "/setup", sender_id=101),
            ]
            updates.extend(
                Update(index, 101, answer, sender_id=101)
                for index, answer in enumerate(
                    [
                        "Новая роль",
                        "Новая аудитория",
                        "Новый продукт",
                        "Спокойный тон",
                        "Без клише",
                        "Написать «старт»",
                    ],
                    4,
                )
            )

            store, _telegram, codex = self.run_updates(root, updates)

            self.assertEqual([], codex.calls)
            profile = (
                store.context(101).workspace / "profile" / "brand-profile.md"
            ).read_text(encoding="utf-8")
            self.assertIn("Новая роль", profile)
            self.assertNotIn("Старая роль", profile)

    def test_setup_rejects_long_answer_without_advancing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            updates = [
                Update(1, 101, "/setup", sender_id=101),
                Update(2, 101, "x" * 1001, sender_id=101),
            ]
            updates.extend(
                Update(index, 101, answer, sender_id=101)
                for index, answer in enumerate(
                    [
                        "Бизнес-консультант",
                        "Предприниматели",
                        "Диагностика",
                        "Прямой тон",
                        "Без обещаний",
                        "Написать «диагностика»",
                    ],
                    3,
                )
            )

            store, telegram, codex = self.run_updates(root, updates)

            self.assertEqual([], codex.calls)
            self.assertTrue(any("до 1000" in text.lower() for _, text in telegram.sent))
            profile = (
                store.context(101).workspace / "profile" / "brand-profile.md"
            ).read_text(encoding="utf-8")
            self.assertIn("Бизнес-консультант", profile)
            self.assertNotIn("x" * 100, profile)

    def test_profile_and_examples_survive_new_store_instance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            answers = ["Роль", "Аудитория", "Продукт", "Тон", "Запреты", "CTA"]
            updates = [Update(1, 101, "/setup", sender_id=101)]
            updates.extend(
                Update(index, 101, answer, sender_id=101)
                for index, answer in enumerate(answers, 2)
            )
            updates.append(Update(8, 101, "/example Мой пост", sender_id=101))
            self.run_updates(root, updates)

            store = self.make_store(root)
            context = store.context(101)

            self.assertIn("Роль", (context.workspace / "profile/brand-profile.md").read_text(encoding="utf-8"))
            self.assertIn("Мой пост", (context.workspace / "profile/example-posts.md").read_text(encoding="utf-8"))

    def test_example_adds_author_text_and_profile_reports_count(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store, telegram, codex = self.run_updates(
                root,
                [
                    Update(1, 101, "/example", sender_id=101),
                    Update(2, 101, "/example Мой сильный авторский пост.", sender_id=101),
                    Update(3, 101, "/profile", sender_id=101),
                ],
            )

            self.assertEqual([], codex.calls)
            examples = (
                store.context(101).workspace / "profile" / "example-posts.md"
            ).read_text(encoding="utf-8")
            self.assertIn("Мой сильный авторский пост.", examples)
            self.assertTrue(any("после /example" in text.lower() for _, text in telegram.sent))
            self.assertTrue(any("примеров: 1" in text.lower() for _, text in telegram.sent))

    def test_pack_expands_to_all_three_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _store, _telegram, codex = self.run_updates(
                root,
                [Update(1, 101, "/pack Как собственнику выйти из операционки", sender_id=101)],
            )

            self.assertEqual(1, len(codex.calls))
            prompt = codex.calls[0][0]
            self.assertIn("Telegram-пост", prompt)
            self.assertIn("7–9 слайдов", prompt)
            self.assertIn("ровно 5 хуков", prompt)

    def test_voice_is_kept_in_history_for_the_followup_pack_command(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _store, _telegram, codex = self.run_updates(
                root,
                [
                    Update(1, 101, "", voice_file_id="voice", sender_id=101),
                    Update(
                        2,
                        101,
                        "/pack Используй только факты из предыдущей голосовой.",
                        sender_id=101,
                    ),
                ],
                transcriber=FixedTranscriber(),
            )

            self.assertEqual(2, len(codex.calls))
            followup_prompt, followup_history = codex.calls[1]
            self.assertIn("полный контент-пакет", followup_prompt)
            self.assertTrue(
                any("прогулке с дочерью" in item["text"] for item in followup_history)
            )

    def test_doctor_checks_workspace_profile_and_voice_without_model(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _store, telegram, codex = self.run_updates(
                root,
                [Update(1, 101, "/doctor", sender_id=101)],
            )

            self.assertEqual([], codex.calls)
            report = telegram.sent[0][1].lower()
            self.assertIn("рабочая папка: доступна", report)
            self.assertIn("профиль: не заполнен", report)
            self.assertIn("голосовые: не настроены", report)


if __name__ == "__main__":
    unittest.main()
