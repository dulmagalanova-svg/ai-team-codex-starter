import os
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from src.legacy_migration import MigrationError, apply_migration, inspect_legacy


class LegacyMigrationTest(unittest.TestCase):
    def make_source(self, root: Path, owners="42") -> Path:
        source = root / "intensiv-starter"
        (source / "secrets").mkdir(parents=True)
        (source / "core").mkdir()
        (source / "CLAUDE.md").write_text("Ты — помощник ученицы.", encoding="utf-8")
        (source / "core" / "USER.md").write_text("Пользователь: Анна", encoding="utf-8")
        (source / "secrets" / "channel.env").write_text(
            "TELEGRAM_BOT_TOKEN=123456:TEST_TOKEN_VALUE\n"
            f"TELEGRAM_ALLOWED_USER_IDS={owners}\n"
            "AGENT_ID=anna-helper\n",
            encoding="utf-8",
        )
        return source

    def test_inspects_valid_legacy_project_without_exposing_token(self):
        with tempfile.TemporaryDirectory() as directory:
            source = self.make_source(Path(directory))
            output = io.StringIO()
            with redirect_stdout(output):
                plan = inspect_legacy(source)
            self.assertEqual(42, plan.owner_id)
            self.assertEqual("anna-helper", plan.agent_name)
            self.assertNotIn("TEST_TOKEN_VALUE", output.getvalue())

    def test_multiple_owner_ids_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            source = self.make_source(Path(directory), owners="42, 43")
            with self.assertRaises(MigrationError):
                inspect_legacy(source)

    def test_apply_migration_preserves_source_and_writes_secure_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.make_source(root)
            before = {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
            target = root / "ai-team-codex-starter"
            (target / "templates").mkdir(parents=True)
            (target / "templates" / "AGENTS.md").write_text("Базовые правила", encoding="utf-8")
            report = apply_migration(inspect_legacy(source), target)
            env = (target / ".env").read_text(encoding="utf-8")
            card = (target / "agent-workspace" / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("TELEGRAM_OWNER_ID=42", env)
            self.assertIn("123456:TEST_TOKEN_VALUE", env)
            mode = (target / ".env").stat().st_mode
            if os.name == "posix":
                self.assertEqual(0o600, mode & 0o777)
            else:
                self.assertTrue(mode & 0o200)  # Windows supports the read-only flag, not POSIX modes.
            self.assertIn("Ты — помощник ученицы.", card)
            self.assertNotIn("TEST_TOKEN_VALUE", str(report))
            after = {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
            self.assertEqual(before, after)

    def test_dry_run_does_not_write_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.make_source(root)
            target = root / "target"
            apply_migration(inspect_legacy(source), target, dry_run=True)
            self.assertFalse(target.exists())

    def test_refuses_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.make_source(root)
            outside = root / "outside.txt"
            outside.write_text("secret", encoding="utf-8")
            try:
                (source / "core" / "escape.md").symlink_to(outside)
            except OSError as error:
                if getattr(error, "winerror", None) == 1314:
                    self.skipTest("Windows: symbolic link privilege unavailable")
                raise
            with self.assertRaises(MigrationError):
                inspect_legacy(source)

    def test_refuses_existing_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.make_source(root)
            target = root / "target"
            target.mkdir()
            (target / ".env").write_text("existing", encoding="utf-8")
            with self.assertRaises(MigrationError):
                apply_migration(inspect_legacy(source), target)


if __name__ == "__main__":
    unittest.main()
