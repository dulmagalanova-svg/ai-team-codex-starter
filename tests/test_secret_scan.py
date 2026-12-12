import tempfile
import unittest
from pathlib import Path

from scripts.scan_secrets import findings


class SecretScanTest(unittest.TestCase):
    def test_allows_only_the_published_repository_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "README.md").write_text(
                "https://github.com/dulmagalanova-svg/ai-team-codex-starter.git",
                encoding="utf-8",
            )
            self.assertEqual([], findings(root))

    def test_still_rejects_client_marker_outside_public_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = "Dul" + "ma"
            (root / "note.md").write_text(f"Private {marker} note", encoding="utf-8")
            self.assertTrue(any("client marker" in item for item in findings(root)))

    def test_still_rejects_telegram_token(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            token = "12345678:" + "abcdefghijklmnopqrstuvwxyzABCDE"
            (root / "note.md").write_text(token, encoding="utf-8")
            self.assertTrue(any("Telegram bot token" in item for item in findings(root)))


if __name__ == "__main__":
    unittest.main()
