import tempfile
import unittest
from pathlib import Path

from src.runtime import Runtime
from src.telegram import Update


class FakeTelegram:
    def __init__(self, updates): self.updates, self.sent, self.sent_documents = updates, [], []
    def poll(self, offset): return self.updates
    def send(self, text): self.sent.append(text)
    def download_voice(self, file_id, destination): destination.write_bytes(b"audio")
    def download_document(self, file_id, destination): destination.write_bytes(b"document")
    def send_document(self, path, caption=""): self.sent_documents.append((path, caption))


class FakeCodex:
    def ask(self, text, history):
        return "Ответ: " + text


class FakeTranscriber:
    def transcribe(self, path):
        self.path = path
        return "Надиктованная задача"


class FailingTranscriber:
    def transcribe(self, path):
        self.path = path
        raise RuntimeError("temporary speech-to-text failure")


class RuntimeTest(unittest.TestCase):
    def test_workspace_is_canonical_before_computing_document_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            alias = root / "folder" / ".." / "workspace"
            runtime = Runtime(FakeTelegram([]), FakeCodex(), root / "state", workspace=alias)
            self.assertEqual((root.resolve() / "workspace"), runtime.workspace)

    def test_roundtrip_and_persistent_offset_history(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            telegram = FakeTelegram([Update(5, 42, "Привет")])
            runtime = Runtime(telegram, FakeCodex(), state)
            runtime.tick()
            self.assertEqual(["Ответ: Привет"], telegram.sent)
            self.assertEqual("6", (state / "offset.txt").read_text(encoding="utf-8"))
            self.assertIn("Привет", (state / "history.jsonl").read_text(encoding="utf-8"))

    def test_start_has_deterministic_safe_reply(self):
        with tempfile.TemporaryDirectory() as directory:
            telegram = FakeTelegram([Update(1, 42, "/start")])
            Runtime(telegram, FakeCodex(), Path(directory)).tick()
            self.assertIn("готов", telegram.sent[0].lower())

    def test_voice_is_transcribed_then_answered_and_temp_file_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            telegram = FakeTelegram([Update(7, 42, "", "voice-file")])
            transcriber = FakeTranscriber()
            Runtime(telegram, FakeCodex(), state, transcriber=transcriber).tick()
            self.assertEqual(["Ответ: Надиктованная задача"], telegram.sent)
            self.assertIn("Надиктованная задача", (state / "history.jsonl").read_text(encoding="utf-8"))
            self.assertEqual(".ogg", transcriber.path.suffix)
            self.assertFalse(transcriber.path.exists())

    def test_voice_without_key_returns_setup_hint(self):
        with tempfile.TemporaryDirectory() as directory:
            telegram = FakeTelegram([Update(8, 42, "", "voice-file")])
            Runtime(telegram, FakeCodex(), Path(directory)).tick()
            self.assertIn("voice_setup.py", telegram.sent[0])

    def test_failed_voice_transcription_is_safe_and_does_not_loop_forever(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            telegram = FakeTelegram([Update(9, 42, "", "voice-file")])
            transcriber = FailingTranscriber()
            Runtime(telegram, FakeCodex(), state, transcriber=transcriber).tick()
            self.assertIn("Не удалось распознать голосовое", telegram.sent[0])
            self.assertEqual("10", (state / "offset.txt").read_text(encoding="utf-8"))
            self.assertFalse(transcriber.path.exists())

    def test_document_is_saved_in_workspace_and_passed_to_codex(self):
        class InspectingCodex:
            def ask(self, text, history):
                self.text = text
                return "Документ прочитан"

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            telegram = FakeTelegram([
                Update(
                    14, 42, "Сделай резюме", document_file_id="doc-id",
                    document_file_name="brief.pdf", document_mime_type="application/pdf",
                    document_file_size=8,
                )
            ])
            codex = InspectingCodex()
            Runtime(telegram, codex, root / "state", workspace=workspace).tick()
            inbox = list((workspace / "inbox").iterdir())
            self.assertEqual(1, len(inbox))
            self.assertEqual(b"document", inbox[0].read_bytes())
            self.assertIn("inbox/", codex.text)
            self.assertIn("Сделай резюме", codex.text)

    def test_unsafe_or_too_large_document_is_rejected_without_download(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            for name, size in ((".env", 10), ("AGENTS.md", 10), ("report.pdf", 30 * 1024 * 1024)):
                telegram = FakeTelegram([
                    Update(
                        20, 42, "", document_file_id="doc-id",
                        document_file_name=name, document_file_size=size,
                    )
                ])
                Runtime(telegram, FakeCodex(), root / ("state-" + name.replace("/", "_")), workspace=workspace).tick()
                self.assertIn("не принят", telegram.sent[0].lower())
            self.assertFalse((workspace / "inbox").exists())

    def test_codex_can_return_only_regular_files_from_outbox(self):
        class FileCodex:
            def __init__(self, workspace): self.workspace = workspace
            def ask(self, text, history):
                outbox = self.workspace / "outbox"
                outbox.mkdir()
                (outbox / "result.txt").write_text("готово", encoding="utf-8")
                return "Подготовила файл.\n[[SEND_FILE:outbox/result.txt]]"

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            telegram = FakeTelegram([Update(30, 42, "Сделай файл")])
            Runtime(telegram, FileCodex(workspace), root / "state", workspace=workspace).tick()
            self.assertEqual(["Подготовила файл."], telegram.sent)
            self.assertEqual("result.txt", telegram.sent_documents[0][0].name)

    def test_outbox_marker_cannot_escape_workspace(self):
        class EscapingCodex:
            def ask(self, text, history):
                return "Файл.\n[[SEND_FILE:../.env]]"

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            telegram = FakeTelegram([Update(31, 42, "Сделай файл")])
            Runtime(telegram, EscapingCodex(), root / "state", workspace=workspace).tick()
            self.assertEqual([], telegram.sent_documents)
            self.assertTrue(any("не удалось отправить" in item.lower() for item in telegram.sent))

