import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from update_starter import UpdateError, apply_archive


def make_archive(files: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, content in files.items():
            archive.writestr(f"ai-team-codex-starter-main/{name}", content)
    return output.getvalue()


class StarterUpdateTest(unittest.TestCase):
    def test_protects_managed_google_service(self):
        from update_starter import validate_target
        with tempfile.TemporaryDirectory() as directory:
            target = self.make_target(Path(directory))
            (target / "google_workspace_setup.py").touch()
            self.assertEqual(validate_target(target), target)
            (target / ".google-v6-managed").touch()
            with self.assertRaises(UpdateError):
                validate_target(target)

    def make_target(self, parent: Path) -> Path:
        target = parent / "ai-team-codex-starter"
        (target / "src").mkdir(parents=True)
        (target / "agent-workspace").mkdir()
        (target / ".state").mkdir()
        (target / "src" / "main.py").write_text("OLD = True\n", encoding="utf-8")
        (target / "start.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        (target / ".env").write_text("TOKEN=secret\n", encoding="utf-8")
        (target / "agent-workspace" / "AGENTS.md").write_text(
            "Моя личность", encoding="utf-8"
        )
        (target / ".state" / "history.jsonl").write_text(
            '{"message":"memory"}\n', encoding="utf-8"
        )
        return target

    def valid_archive(self) -> bytes:
        return make_archive(
            {
                "src/main.py": b"NEW = True\n",
                "start.sh": b"#!/usr/bin/env bash\npython3 -m src.main\n",
                "voice_setup.py": b"print('voice')\n",
                "tests/test_smoke.py": b"import unittest\n",
                ".env": b"TOKEN=attacker\n",
                "agent-workspace/AGENTS.md": b"replaced\n",
                ".state/history.jsonl": b"replaced\n",
            }
        )

    def test_updates_code_and_preserves_secrets_personality_and_state(self):
        with tempfile.TemporaryDirectory() as directory:
            target = self.make_target(Path(directory))
            backup = apply_archive(target, self.valid_archive(), validator=lambda _: None)

            self.assertEqual("NEW = True\n", (target / "src" / "main.py").read_text())
            self.assertTrue((target / "voice_setup.py").is_file())
            self.assertEqual("TOKEN=secret\n", (target / ".env").read_text())
            self.assertEqual(
                "Моя личность", (target / "agent-workspace" / "AGENTS.md").read_text()
            )
            self.assertIn("memory", (target / ".state" / "history.jsonl").read_text())
            self.assertEqual("OLD = True\n", (backup / "src" / "main.py").read_text())

    def test_rejects_archive_path_traversal_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = self.make_target(root)
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as archive:
                archive.writestr("ai-team-codex-starter-main/../../escape", "bad")
                archive.writestr("ai-team-codex-starter-main/src/main.py", "new")
                archive.writestr("ai-team-codex-starter-main/start.sh", "start")
                archive.writestr("ai-team-codex-starter-main/voice_setup.py", "voice")

            with self.assertRaises(UpdateError):
                apply_archive(target, output.getvalue(), validator=lambda _: None)
            self.assertFalse((root / "escape").exists())
            self.assertEqual("OLD = True\n", (target / "src" / "main.py").read_text())

    def test_accepts_github_root_directory_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            target = self.make_target(Path(directory))
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as archive:
                archive.writestr("ai-team-codex-starter-main/", b"")
                archive.writestr("ai-team-codex-starter-main/src/main.py", b"NEW = True\n")
                archive.writestr("ai-team-codex-starter-main/start.sh", b"start\n")
                archive.writestr("ai-team-codex-starter-main/voice_setup.py", b"voice\n")

            apply_archive(target, output.getvalue(), validator=lambda _: None)
            self.assertEqual("NEW = True\n", (target / "src" / "main.py").read_text())

    def test_rolls_back_overwrites_and_new_files_when_validation_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            target = self.make_target(Path(directory))

            def fail(_: Path) -> None:
                raise UpdateError("validation failed")

            with self.assertRaises(UpdateError):
                apply_archive(target, self.valid_archive(), validator=fail)
            self.assertEqual("OLD = True\n", (target / "src" / "main.py").read_text())
            self.assertFalse((target / "voice_setup.py").exists())
            self.assertEqual("TOKEN=secret\n", (target / ".env").read_text())

    def test_refuses_unrelated_target_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "other"
            target.mkdir()
            with self.assertRaises(UpdateError):
                apply_archive(target, self.valid_archive(), validator=lambda _: None)

    def test_refuses_symlinked_code_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = self.make_target(root)
            outside = root / "outside"
            outside.mkdir()
            (outside / "main.py").write_text("OUTSIDE = True\n", encoding="utf-8")
            (target / "src" / "main.py").unlink()
            (target / "src").rmdir()
            (target / "src").symlink_to(outside, target_is_directory=True)

            with self.assertRaises(UpdateError):
                apply_archive(target, self.valid_archive(), validator=lambda _: None)
            self.assertEqual("OUTSIDE = True\n", (outside / "main.py").read_text())


if __name__ == "__main__":
    unittest.main()
