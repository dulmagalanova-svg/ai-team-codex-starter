import tempfile
import unittest
from pathlib import Path

from service_install import render_unit, write_unit


class ServiceInstallTest(unittest.TestCase):
    def test_unit_runs_starter_and_restarts_after_failure(self):
        root = Path("/root/ai-team-codex-starter").resolve()
        unit = render_unit(root=root, home=Path("/root"))
        self.assertIn(f"WorkingDirectory={root}", unit)
        self.assertIn(f"ExecStart={root / 'start.sh'}", unit)
        self.assertIn("Restart=on-failure", unit)
        self.assertIn("WantedBy=multi-user.target", unit)

    def test_write_unit_is_idempotent_and_does_not_touch_env(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "starter"
            root.mkdir()
            (root / "start.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
            env = root / ".env"
            env.write_text("TELEGRAM_BOT_TOKEN=secret\n", encoding="utf-8")
            unit_path = Path(directory) / "ai-agent.service"

            first = write_unit(root=root, unit_path=unit_path, home=Path("/root"))
            second = write_unit(root=root, unit_path=unit_path, home=Path("/root"))

            self.assertEqual(first, second)
            self.assertEqual("TELEGRAM_BOT_TOKEN=secret\n", env.read_text(encoding="utf-8"))
            self.assertNotIn("secret", unit_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
