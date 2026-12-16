import tempfile
import unittest
from pathlib import Path

from src.codex import CodexRunner


class CodexRunnerTest(unittest.TestCase):
    def test_allows_workspace_writes_without_disabling_the_sandbox(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "AGENTS.md").write_text("Ты помощник.", encoding="utf-8")
            seen = {}
            def run(command, **kwargs):
                seen["command"] = command
                seen["encoding"] = kwargs.get("encoding")
                seen["env"] = kwargs.get("env")
                Path(command[command.index("-o") + 1]).write_text("Готово", encoding="utf-8")
                return type("Result", (), {"returncode": 0, "stderr": ""})()
            answer = CodexRunner(root, run=run).ask("Сделай план", [])
            self.assertEqual("Готово", answer)
            self.assertEqual("utf-8", seen["encoding"])
            self.assertIsNotNone(seen["env"])
            self.assertFalse(any(k.startswith(("GWSCLI_", "GOOGLE_")) for k in seen["env"]))
            self.assertIn('default_permissions="telegram-agent"', seen["command"])
            policy, = [arg for arg in seen["command"]
                       if arg.startswith("permissions.telegram-agent.filesystem=")]
            self.assertIn('":root"="read"', policy)
            self.assertIn('":project_roots"={"."="write",".agents"="write"', policy)
            self.assertIn('".codex"="read",".git"="read"', policy)
            self.assertNotIn("danger-full-access", seen["command"])
            self.assertNotIn("read-only", seen["command"])
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", seen["command"])
            self.assertIn("never", seen["command"])
            self.assertIn("--ephemeral", seen["command"])
            self.assertIn("--ignore-user-config", seen["command"])
            self.assertEqual(str(root), seen["command"][seen["command"].index("-C") + 1])
            self.assertNotIn("--add-dir", seen["command"])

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

