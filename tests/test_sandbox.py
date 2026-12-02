import unittest

from src.sandbox import bubblewrap_ready


class SandboxPrerequisiteTest(unittest.TestCase):
    def test_linux_requires_bubblewrap_on_path(self):
        self.assertFalse(bubblewrap_ready("Linux", which=lambda _name: None))
        self.assertTrue(
            bubblewrap_ready("Linux", which=lambda name: "/usr/bin/bwrap" if name == "bwrap" else None)
        )

    def test_macos_does_not_require_bubblewrap(self):
        self.assertTrue(bubblewrap_ready("Darwin", which=lambda _name: None))


if __name__ == "__main__":
    unittest.main()
