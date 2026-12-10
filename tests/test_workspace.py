import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.workspace import list_skills, prepare_workspace


class WorkspaceTest(unittest.TestCase):
    def test_prepare_creates_private_working_layout_and_proves_write_access(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "agent-workspace"

            status = prepare_workspace(workspace)

            self.assertTrue(status.writable)
            self.assertEqual(workspace / ".agents" / "skills", status.skills_dir)
            for relative in (
                ".agents",
                ".agents/skills",
                "knowledge",
                "drafts",
                "inbox",
                "outbox",
            ):
                path = workspace / relative
                self.assertTrue(path.is_dir(), relative)
                self.assertEqual(0o700, path.stat().st_mode & 0o777, relative)
            self.assertEqual([], list(status.skills_dir.glob(".write-test-*")))

    def test_prepare_rejects_symlinked_skills_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            outside = root / "outside"
            (workspace / ".agents").mkdir(parents=True)
            outside.mkdir()
            (workspace / ".agents" / "skills").symlink_to(outside, target_is_directory=True)

            status = prepare_workspace(workspace)

            self.assertFalse(status.writable)
            self.assertIn("символ", status.message.lower())
            self.assertEqual([], list(outside.iterdir()))

    def test_prepare_rejects_symlinked_agents_parent_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            outside = root / "outside"
            workspace.mkdir()
            outside.mkdir()
            (workspace / ".agents").symlink_to(outside, target_is_directory=True)

            status = prepare_workspace(workspace)

            self.assertFalse(status.writable)
            self.assertIn("символ", status.message.lower())
            self.assertEqual([], list(outside.iterdir()))

    def test_prepare_reports_permission_failure_without_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            with patch(
                "src.workspace.tempfile.NamedTemporaryFile",
                side_effect=PermissionError("denied"),
            ):
                status = prepare_workspace(workspace)

            self.assertFalse(status.writable)
            self.assertIn("запис", status.message.lower())

    def test_list_skills_returns_only_visible_directories_with_regular_skill_file(self):
        with tempfile.TemporaryDirectory() as directory:
            skills = Path(directory) / ".agents" / "skills"
            (skills / "goal-planner").mkdir(parents=True)
            (skills / "goal-planner" / "SKILL.md").write_text("goal", encoding="utf-8")
            (skills / "draft-only").mkdir()
            (skills / ".hidden").mkdir()
            (skills / ".hidden" / "SKILL.md").write_text("hidden", encoding="utf-8")
            outside = Path(directory) / "outside.md"
            outside.write_text("outside", encoding="utf-8")
            (skills / "linked").mkdir()
            (skills / "linked" / "SKILL.md").symlink_to(outside)

            self.assertEqual(["goal-planner"], list_skills(Path(directory)))


if __name__ == "__main__":
    unittest.main()
