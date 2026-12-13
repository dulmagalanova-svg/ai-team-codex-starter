import tempfile
import unittest
from pathlib import Path

from server_configure import ConfigInputError, parse_allowed_ids, render_env, write_env
from service_install import render_unit


ROOT = Path(__file__).resolve().parent.parent


class OperationalContractTest(unittest.TestCase):
    def test_server_config_uses_allowlist_and_never_shell_export(self):
        content = render_env(
            "123456:TEST_TOKEN_VALUE",
            "101,202,303",
            "gsk_example_voice",
        )
        self.assertIn("TELEGRAM_ALLOWED_IDS=101,202,303", content)
        self.assertIn("/home/ai-marketer/.local/bin/codex", content)
        self.assertNotIn("export ", content)

    def test_server_config_rejects_bad_ids_and_overwrite(self):
        for value in ("", "101,101", "101,bad", "-1"):
            with self.subTest(value=value), self.assertRaises(ConfigInputError):
                parse_allowed_ids(value)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "agent.env"
            write_env(path, "A=B\n")
            self.assertEqual(0o600, path.stat().st_mode & 0o777)
            with self.assertRaises(FileExistsError):
                write_env(path, "A=C\n")

    def test_systemd_unit_is_unprivileged_hardened_and_restartable(self):
        unit = render_unit()
        self.assertIn("User=ai-marketer", unit)
        self.assertIn("Group=ai-marketer", unit)
        self.assertIn("Restart=on-failure", unit)
        self.assertIn("NoNewPrivileges=true", unit)
        self.assertIn("ProtectSystem=strict", unit)
        self.assertIn("UMask=0077", unit)
        self.assertNotIn("User=root", unit)
        self.assertNotIn("TELEGRAM_BOT_TOKEN", unit)
        example = (ROOT / "systemd/ai-marketer-agent.service.example").read_text(
            encoding="utf-8"
        )
        self.assertEqual(unit, example)

    def test_installer_and_lessons_cover_the_promised_newbie_path(self):
        installer = (ROOT / "install.sh").read_text(encoding="utf-8")
        copied_root_files = installer.split("for file in ", 1)[1].split("; do", 1)[0]
        self.assertIn("install.sh", copied_root_files.split())
        self.assertIn("https://chatgpt.com/codex/install.sh", installer)
        self.assertIn("login --device-auth", installer)
        self.assertIn("server_configure.py", installer)
        self.assertIn("service_install.py", installer)
        self.assertIn("doctor.py", installer)
        self.assertIn("python3-pil", installer)
        self.assertIn("fonts-dejavu-core", installer)
        self.assertTrue((ROOT / "docs/LESSON-1-INSTALL.md").is_file())
        self.assertTrue((ROOT / "docs/LESSON-2-CONTENT.md").is_file())
        self.assertIn("120 минут", (ROOT / "docs/LIMITATIONS.md").read_text(encoding="utf-8"))

    def test_uninstall_runbook_names_external_token_revocation(self):
        text = (ROOT / "docs/UNINSTALL-AND-REVOKE.md").read_text(encoding="utf-8")
        self.assertIn("BotFather", text)
        self.assertIn("Groq", text)
        self.assertIn("Codex", text)

    def test_updater_checks_before_swap_and_has_rollback(self):
        updater = (ROOT / "update.sh").read_text(encoding="utf-8")
        copied_directories = updater.split("for path in ", 1)[1].split("; do", 1)[0]
        copied_root_files = updater.split("for file in ", 1)[1].split("; do", 1)[0]
        self.assertIn(".github", copied_directories.split())
        self.assertIn("install.sh", copied_root_files.split())
        self.assertIn("python3 -m unittest discover", updater)
        self.assertIn("scripts/scan_secrets.py", updater)
        self.assertIn('backup="$APP_DIR.previous-$stamp"', updater)
        self.assertIn('mv "$backup" "$APP_DIR"', updater)
        self.assertIn('systemctl is-active --quiet "$SERVICE"', updater)
        self.assertNotIn("agent.env", updater.split("cp -a")[-1])

    def test_ci_installs_png_dependencies_before_running_tests(self):
        workflow = (ROOT / ".github/workflows/ai-marketer-mini-tests.yml").read_text(
            encoding="utf-8"
        )
        install_step = workflow.index("Install PNG dependencies")
        tests_step = workflow.index("Python tests")
        self.assertLess(install_step, tests_step)
        self.assertIn("python3-pil", workflow)
        self.assertIn("fonts-dejavu-core", workflow)


if __name__ == "__main__":
    unittest.main()
