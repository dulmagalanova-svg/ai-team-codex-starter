import tempfile
import unittest
from pathlib import Path

from src.codex import CodexRunner


class CodexRunnerTest(unittest.TestCase):
    def test_builds_fail_closed_read_only_command_and_returns_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "AGENTS.md").write_text("Ты помощник.", encoding="utf-8")
            seen = {}
            def run(command, **kwargs):
                seen["command"] = command
                Path(command[command.index("-o") + 1]).write_text("Готово", encoding="utf-8")
                return type("Result", (), {"returncode": 0, "stderr": ""})()
            answer = CodexRunner(root, run=run).ask("Сделай план", [])
            self.assertEqual("Готово", answer)
            self.assertIn("read-only", seen["command"])
            self.assertIn("never", seen["command"])
            self.assertIn("--ephemeral", seen["command"])

    def test_rejects_missing_agent_card_and_empty_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(RuntimeError):
                CodexRunner(root).ask("x", [])
            (root / "AGENTS.md").write_text("role", encoding="utf-8")
            def run(command, **kwargs):
                Path(command[command.index("-o") + 1]).write_text("", encoding="utf-8")
                return type("Result", (), {"returncode": 0, "stderr": ""})()
            with self.assertRaises(RuntimeError):
                CodexRunner(root, run=run).ask("x", [])

