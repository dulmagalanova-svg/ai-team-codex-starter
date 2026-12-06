import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.config import ConfigError, load_config, validate_agent_name


class ConfigTest(unittest.TestCase):
    def test_valid_agent_name(self):
        self.assertEqual("my-agent-2", validate_agent_name("my-agent-2"))

    def test_rejects_unsafe_agent_name(self):
        for value in ("", "../agent", "my agent", "агент", "agent_name"):
            with self.subTest(value=value), self.assertRaises(ConfigError):
                validate_agent_name(value)

    def test_loads_owner_only_config_and_resolves_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {
                "AGENT_NAME": "helper",
                "TELEGRAM_BOT_TOKEN": "123456:TEST_TOKEN_VALUE",
                "TELEGRAM_OWNER_ID": "42424242",
                "AGENT_WORKSPACE": str(root / "workspace"),
                "AGENT_STATE_DIR": str(root / "state"),
                "AGENT_ATTACHMENTS_DIR": str(root / "attachments"),
                "GROQ_API_KEY": "gsk_example_voice_key",
            }
            with patch.dict(os.environ, env, clear=True):
                config = load_config()
            self.assertEqual(42424242, config.owner_id)
            self.assertEqual((root / "workspace").resolve(), config.workspace)
            self.assertEqual("gsk_example_voice_key", config.groq_api_key)

    def test_missing_or_invalid_secrets_fail_closed(self):
        base = {
            "AGENT_NAME": "helper",
            "TELEGRAM_OWNER_ID": "42424242",
            "AGENT_WORKSPACE": "/tmp/helper/workspace",
            "AGENT_STATE_DIR": "/tmp/helper/state",
            "AGENT_ATTACHMENTS_DIR": "/tmp/helper/attachments",
        }
        for token in (None, "", "not-a-token"):
            env = dict(base)
            if token is not None:
                env["TELEGRAM_BOT_TOKEN"] = token
            with self.subTest(token=token), patch.dict(os.environ, env, clear=True):
                with self.assertRaises(ConfigError):
                    load_config()

    def test_relative_paths_are_rejected(self):
        env = {
            "AGENT_NAME": "helper",
            "TELEGRAM_BOT_TOKEN": "123456:TEST_TOKEN_VALUE",
            "TELEGRAM_OWNER_ID": "42424242",
            "AGENT_WORKSPACE": "relative/workspace",
            "AGENT_STATE_DIR": "/tmp/helper/state",
            "AGENT_ATTACHMENTS_DIR": "/tmp/helper/attachments",
        }
        with patch.dict(os.environ, env, clear=True), self.assertRaises(ConfigError):
            load_config()


if __name__ == "__main__":
    unittest.main()
