import os
import tempfile
import unittest
from pathlib import Path

from server_relocate import relocate


class ServerRelocateTest(unittest.TestCase):
    def test_updates_only_machine_specific_paths_and_preserves_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            env = root / ".env"
            env.write_text(
                "AGENT_NAME=katie\n"
                "TELEGRAM_BOT_TOKEN=123456:secret-token\n"
                "TELEGRAM_OWNER_ID=42\n"
                "AGENT_WORKSPACE=/Users/student/ai-team-codex-starter/agent-workspace\n"
                "AGENT_STATE_DIR=/Users/student/ai-team-codex-starter/.state\n"
                "AGENT_ATTACHMENTS_DIR=/Users/student/ai-team-codex-starter/.state/attachments\n"
                "GROQ_API_KEY=gsk_secret\n",
                encoding="utf-8",
            )
            workspace = root / "agent-workspace"
            workspace.mkdir()
            card = workspace / "AGENTS.md"
            card.write_text("Ты помощник.", encoding="utf-8")
            workspace.chmod(0o555)
            card.chmod(0o444)
            relocate(root)
            content = env.read_text(encoding="utf-8")
            self.assertIn("TELEGRAM_BOT_TOKEN=123456:secret-token", content)
            self.assertIn("GROQ_API_KEY=gsk_secret", content)
            self.assertIn(f"AGENT_WORKSPACE={root / 'agent-workspace'}", content)
            self.assertIn(f"AGENT_STATE_DIR={root / '.state'}", content)
            self.assertIn(
                f"AGENT_ATTACHMENTS_DIR={root / '.state' / 'attachments'}", content
            )
            self.assertNotIn("/Users/student", content)
            mode = os.stat(env).st_mode
            if os.name == "posix":
                self.assertEqual(0o600, mode & 0o777)
            else:
                self.assertTrue(mode & 0o200)  # Windows supports the read-only flag, not POSIX modes.
            self.assertTrue(os.stat(workspace).st_mode & 0o200)
            self.assertTrue(os.stat(card).st_mode & 0o200)

    def test_missing_env_fails_without_creating_one(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(FileNotFoundError):
                relocate(root)
            self.assertFalse((root / ".env").exists())


if __name__ == "__main__":
    unittest.main()
