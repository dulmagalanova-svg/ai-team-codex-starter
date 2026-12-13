import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.config import ConfigError, load_config
from src.multitenant import MAX_INPUT_CHARS, MultiUserRuntime, UserStore
from src.telegram import Update


class FakeTelegram:
    def __init__(self, updates):
        self.updates = updates
        self.sent = []
        self.next_offset = 0

    def poll(self, _offset):
        self.next_offset = max((item.update_id for item in self.updates), default=-1) + 1
        return self.updates

    def send(self, text, chat_id=None):
        self.sent.append((chat_id, text))


class RecordingCodex:
    def __init__(self):
        self.calls = []

    def ask(self, text, history):
        self.calls.append((text, history))
        return "Черновик готов"


class ProductRequirementsTest(unittest.TestCase):
    def base_env(self, root: Path) -> dict[str, str]:
        return {
            "AGENT_NAME": "content-helper",
            "TELEGRAM_BOT_TOKEN": "123456:TEST_TOKEN_VALUE",
            "TELEGRAM_ALLOWED_IDS": "101, 202,303",
            "AGENT_DATA_ROOT": str(root / "data"),
            "CODEX_BIN": "/home/ai-marketer/.local/bin/codex",
            "GROQ_API_KEY": "gsk_example_only",
        }

    def make_store(self, root: Path) -> UserStore:
        card = root / "AGENTS.md"
        card.write_text("Ты AI-маркетолог. Создавай только черновики.", encoding="utf-8")
        return UserStore(
            root=root / "data",
            roles={101: "owner", 202: "allowed", 303: "allowed"},
            agent_card=card,
        )

    def test_allowed_ids_supports_owner_and_multiple_testers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, self.base_env(root), clear=True):
                config = load_config()
        self.assertEqual((101, 202, 303), config.allowed_ids)
        self.assertEqual(101, config.owner_id)

    def test_allowed_ids_rejects_duplicates_invalid_and_empty_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for value in ("", "101,101", "101,-2", "101,abc"):
                env = self.base_env(root)
                env["TELEGRAM_ALLOWED_IDS"] = value
                with self.subTest(value=value), patch.dict(os.environ, env, clear=True):
                    with self.assertRaises(ConfigError):
                        load_config()

    def test_content_commands_expand_into_explicit_tasks(self):
        cases = {
            "/post Новая услуга": "Telegram-пост",
            "/carousel Ошибки найма": "7–9 слайдов",
            "/reels Делегирование": "ровно 5 хуков",
        }
        for index, (incoming, expected) in enumerate(cases.items(), 1):
            with self.subTest(incoming=incoming), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                codex = RecordingCodex()
                telegram = FakeTelegram([Update(index, 101, incoming, sender_id=101)])
                runtime = MultiUserRuntime(
                    telegram,
                    lambda _workspace: codex,
                    self.make_store(root),
                    root / "offset",
                )
                runtime.tick()
                self.assertEqual(1, len(codex.calls))
                self.assertIn(expected, codex.calls[0][0])

    def test_carousel_commands_request_private_png_manifest(self):
        for incoming in (
            "/carousel Ошибки найма",
            "/pack Ошибки найма",
        ):
            with self.subTest(incoming=incoming), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                codex = RecordingCodex()
                telegram = FakeTelegram([Update(1, 101, incoming, sender_id=101)])
                MultiUserRuntime(
                    telegram,
                    lambda _workspace: codex,
                    self.make_store(root),
                    root / "offset",
                ).tick()

                prompt = codex.calls[0][0]
                self.assertIn("[[CAROUSEL_PNG_JSON]]", prompt)
                self.assertIn("[[/CAROUSEL_PNG_JSON]]", prompt)
                self.assertIn("7–9 объектов", prompt)
                self.assertIn("не утверждай", prompt.lower())

    def test_content_command_without_brief_returns_help_without_model_call(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            codex = RecordingCodex()
            telegram = FakeTelegram([Update(1, 101, "/carousel", sender_id=101)])
            MultiUserRuntime(
                telegram,
                lambda _workspace: codex,
                self.make_store(root),
                root / "offset",
            ).tick()
            self.assertEqual([], codex.calls)
            self.assertIn("описание", telegram.sent[0][1].lower())

    def test_oversized_input_is_rejected_before_codex(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            codex = RecordingCodex()
            telegram = FakeTelegram(
                [Update(1, 101, "x" * (MAX_INPUT_CHARS + 1), sender_id=101)]
            )
            MultiUserRuntime(
                telegram,
                lambda _workspace: codex,
                self.make_store(root),
                root / "offset",
            ).tick()
            self.assertEqual([], codex.calls)
            self.assertIn("слишком длин", telegram.sent[0][1].lower())

    def test_content_command_accepts_exactly_twelve_thousand_input_characters(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            codex = RecordingCodex()
            prefix = "/post "
            incoming = prefix + "x" * (MAX_INPUT_CHARS - len(prefix))
            telegram = FakeTelegram([Update(1, 101, incoming, sender_id=101)])
            MultiUserRuntime(
                telegram,
                lambda _workspace: codex,
                self.make_store(root),
                root / "offset",
            ).tick()

            self.assertEqual(1, len(codex.calls))


if __name__ == "__main__":
    unittest.main()
