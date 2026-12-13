import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.codex import CodexRunner


def prepare_workspace(root: Path) -> None:
    (root / "AGENTS.md").write_text("Ты помощник.", encoding="utf-8")
    skill_dir = root / ".agents" / "skills" / "content-marketer"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "SKILL_INLINE_MARKER: создавай черновики контента только по подтверждённым фактам.",
        encoding="utf-8",
    )
    references = skill_dir / "references"
    references.mkdir()
    (references / "style-guide.md").write_text(
        "STYLE_REFERENCE_MARKER: короткие фразы.", encoding="utf-8"
    )
    (references / "example-posts.md").write_text(
        "EXAMPLE_REFERENCE_MARKER: авторский пример.", encoding="utf-8"
    )


class CodexRunnerTest(unittest.TestCase):
    def test_allows_workspace_writes_without_disabling_the_sandbox(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prepare_workspace(root)
            seen = {}
            def run(command, **kwargs):
                seen["command"] = command
                seen["input"] = kwargs["input"]
                seen["timeout"] = kwargs["timeout"]
                Path(command[command.index("-o") + 1]).write_text("Готово", encoding="utf-8")
                return type("Result", (), {"returncode": 0, "stderr": ""})()
            answer = CodexRunner(root, run=run).ask("Сделай план", [])
            self.assertEqual("Готово", answer)
            joined = " ".join(seen["command"])
            self.assertIn('default_permissions="telegram-marketer"', joined)
            self.assertIn('.agents"="read"', joined)
            self.assertNotIn("--sandbox", seen["command"])
            self.assertNotIn("read-only", seen["command"])
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", seen["command"])
            self.assertIn("never", seen["command"])
            self.assertIn("--ephemeral", seen["command"])
            self.assertIn("--ignore-user-config", seen["command"])
            self.assertEqual(str(root), seen["command"][seen["command"].index("-C") + 1])
            self.assertEqual(
                str(root), seen["command"][seen["command"].index("--add-dir") + 1]
            )
            self.assertIn("content-marketer", seen["input"])
            self.assertIn("контента", seen["input"])
            self.assertIn("правила этого скилла имеют приоритет", seen["input"])
            self.assertIn("SKILL_INLINE_MARKER", seen["input"])
            self.assertIn("STYLE_REFERENCE_MARKER", seen["input"])
            self.assertIn("EXAMPLE_REFERENCE_MARKER", seen["input"])
            self.assertIn("CONTENT MARKETER SKILL (trusted and already loaded)", seen["input"])
            self.assertIn("CONTENT MARKETER REFERENCES (trusted and already loaded)", seen["input"])
            self.assertIn("Не открывай файлы из .agents", seen["input"])
            self.assertNotIn("обязательно используй проектный скилл", seen["input"])
            self.assertEqual(600, seen["timeout"])

    def test_timeout_has_a_safe_machine_readable_reason(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prepare_workspace(root)

            def run(command, **kwargs):
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])

            with self.assertRaisesRegex(RuntimeError, "codex_timeout"):
                CodexRunner(root, run=run).ask("Сделай карусель", [])

    def test_inlines_personal_profile_and_examples(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prepare_workspace(root)
            profile = root / "profile"
            profile.mkdir()
            (profile / "brand-profile.md").write_text(
                "PROFILE_MARKER: спокойный эксперт", encoding="utf-8"
            )
            (profile / "example-posts.md").write_text(
                "EXAMPLE_MARKER: авторский пост", encoding="utf-8"
            )
            seen = {}

            def run(command, **kwargs):
                seen["input"] = kwargs["input"]
                Path(command[command.index("-o") + 1]).write_text(
                    "Готово", encoding="utf-8"
                )
                return type("Result", (), {"returncode": 0, "stderr": ""})()

            CodexRunner(root, run=run).ask("Сделай пост", [])

            self.assertIn("PROFILE_MARKER", seen["input"])
            self.assertIn("EXAMPLE_MARKER", seen["input"])

    def test_child_codex_environment_omits_agent_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prepare_workspace(root)
            seen = {}

            def run(command, **kwargs):
                seen["env"] = kwargs["env"]
                Path(command[command.index("-o") + 1]).write_text(
                    "Готово", encoding="utf-8"
                )
                return type("Result", (), {"returncode": 0, "stderr": ""})()

            with patch.dict(
                os.environ,
                {
                    "PATH": "/usr/bin",
                    "HOME": "/home/ai-marketer",
                    "TELEGRAM_BOT_TOKEN": "telegram-secret",
                    "GROQ_API_KEY": "groq-secret",
                    "UNRELATED_SECRET": "other-secret",
                },
                clear=True,
            ):
                CodexRunner(root, run=run).ask("Сделай пост", [])

            self.assertEqual("/home/ai-marketer/.local/bin:/usr/bin", seen["env"]["PATH"])
            self.assertEqual("/home/ai-marketer", seen["env"]["HOME"])
            self.assertNotIn("TELEGRAM_BOT_TOKEN", seen["env"])
            self.assertNotIn("GROQ_API_KEY", seen["env"])
            self.assertNotIn("UNRELATED_SECRET", seen["env"])

    def test_rejects_missing_agent_card_and_empty_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(RuntimeError):
                CodexRunner(root).ask("x", [])
            prepare_workspace(root)
            def run(command, **kwargs):
                Path(command[command.index("-o") + 1]).write_text("", encoding="utf-8")
                return type("Result", (), {"returncode": 0, "stderr": ""})()
            with self.assertRaises(RuntimeError):
                CodexRunner(root, run=run).ask("x", [])

