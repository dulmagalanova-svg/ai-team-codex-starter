import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import configure
import doctor
from src.config import load_config, load_env_file
from update_starter import UpdateError, safe_archive_files
from tests.test_update_starter import make_archive


ROOT = Path(__file__).resolve().parents[1]


class WindowsStartTest(unittest.TestCase):
    def test_powershell_launchers(self):
        for name, required in (("install", ["configure.py", "doctor.py"]),
                               ("start", ["doctor.py", "src.main"])):
            script = (ROOT / (name + ".ps1")).read_text(encoding="ascii")
            for marker in ["$PSScriptRoot", "$LASTEXITCODE", "py.exe", "python.exe", *required]:
                self.assertIn(marker, script)
            self.assertNotIn("Bypass", script)
            if name == "start":
                self.assertNotIn("configure.py", script)

    def test_setup_in_unicode_directory_then_rerun(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp) / "Мой агент"
            (root / "templates").mkdir(parents=True)
            (root / "templates/AGENTS.md").write_text("Моя роль", encoding="utf-8")
            with patch.object(configure, "ROOT", root), redirect_stdout(io.StringIO()), \
                    patch("builtins.input", side_effect=["demo", "42"]), \
                    patch("getpass.getpass", return_value="123456:TEST_TOKEN_VALUE"):
                configure.main()
                env = root / ".env"
                load_env_file(env)
                self.assertEqual(root.resolve() / "agent-workspace", load_config().workspace)
                card = root / "agent-workspace/AGENTS.md"
                card.write_text("Мои правки", encoding="utf-8")
                before = env.read_bytes()
                configure.main()
                self.assertEqual(before, env.read_bytes())
                self.assertEqual("Мои правки", card.read_text(encoding="utf-8"))

    def test_doctor_explains_missing_config_without_linux_or_secrets(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), \
                patch.object(doctor, "__file__", str(Path(tmp) / "doctor.py")), \
                patch("platform.system", return_value="Windows"), \
                patch("shutil.which", return_value=None):
            for bad in (False, True):
                if bad:
                    (Path(tmp) / ".env").write_text("not-a-setting-private", encoding="utf-8")
                with redirect_stdout(io.StringIO()) as log:
                    self.assertEqual(1, doctor.main())
                self.assertNotIn("Bubblewrap", log.getvalue())
                self.assertIn(".env" if bad else "configure.py", log.getvalue())
                self.assertNotIn("private", log.getvalue())

    def test_archive_preserves_windows_local_data(self):
        files = {"start.sh": b"", "voice_setup.py": b"", "src/main.py": b""}
        for path in [".ENV", "AGENT-workspace/AGENTS.md", ".State/history.jsonl", ".Git/config"]:
            result = safe_archive_files(make_archive({**files, path: b"bad"}))
            self.assertNotIn(Path(path), result)
        for path in [r"..\outside", "D:/outside", ".env./extra", "dir/file:stream"]:
            with self.assertRaises(UpdateError):
                safe_archive_files(make_archive({**files, path: b"bad"}))
