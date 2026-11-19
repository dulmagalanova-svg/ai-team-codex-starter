import tempfile
import unittest
from pathlib import Path

from src.runtime import Runtime
from src.telegram import Update


class FakeTelegram:
    def __init__(self, updates): self.updates, self.sent = updates, []
    def poll(self, offset): return self.updates
    def send(self, text): self.sent.append(text)


class FakeCodex:
    def ask(self, text, history):
        return "Ответ: " + text


class RuntimeTest(unittest.TestCase):
    def test_roundtrip_and_persistent_offset_history(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            telegram = FakeTelegram([Update(5, 42, "Привет")])
            runtime = Runtime(telegram, FakeCodex(), state)
            runtime.tick()
            self.assertEqual(["Ответ: Привет"], telegram.sent)
            self.assertEqual("6", (state / "offset.txt").read_text())
            self.assertIn("Привет", (state / "history.jsonl").read_text())

    def test_start_has_deterministic_safe_reply(self):
        with tempfile.TemporaryDirectory() as directory:
            telegram = FakeTelegram([Update(1, 42, "/start")])
            Runtime(telegram, FakeCodex(), Path(directory)).tick()
            self.assertIn("готов", telegram.sent[0].lower())

