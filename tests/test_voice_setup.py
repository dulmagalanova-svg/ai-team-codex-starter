import os
import tempfile
import unittest
from pathlib import Path

from voice_setup import save_groq_key


class VoiceSetupTest(unittest.TestCase):
    def test_adds_key_without_losing_existing_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text("AGENT_NAME=mira\nTELEGRAM_OWNER_ID=42\n", encoding="utf-8")
            save_groq_key(env, "gsk_valid_example_key")
            value = env.read_text(encoding="utf-8")
            self.assertIn("AGENT_NAME=mira", value)
            self.assertIn("GROQ_API_KEY=gsk_valid_example_key", value)
            mode = env.stat().st_mode
            if os.name == "posix":
                self.assertEqual(0o600, mode & 0o777)
            else:
                self.assertTrue(mode & 0o200)  # Windows supports the read-only flag, not POSIX modes.

    def test_replaces_existing_key_once(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text("GROQ_API_KEY=gsk_old\nAGENT_NAME=mira\n", encoding="utf-8")
            save_groq_key(env, "gsk_new_example_key")
            value = env.read_text(encoding="utf-8")
            self.assertNotIn("gsk_old", value)
            self.assertEqual(1, value.count("GROQ_API_KEY="))


if __name__ == "__main__":
    unittest.main()
