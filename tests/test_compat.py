import ast
import unittest
from pathlib import Path

from src.compat import is_supported_python


ROOT = Path(__file__).resolve().parents[1]


class PythonCompatibilityTest(unittest.TestCase):
    def test_accepts_macos_python_39_and_rejects_older_versions(self):
        self.assertTrue(is_supported_python((3, 9, 6)))
        self.assertTrue(is_supported_python((3, 10, 0)))
        self.assertFalse(is_supported_python((3, 8, 20)))

    def test_project_python_parses_with_python_39_grammar(self):
        paths = [
            *ROOT.glob("*.py"),
            *ROOT.joinpath("src").glob("*.py"),
            *ROOT.joinpath("tests").glob("*.py"),
        ]
        for path in paths:
            with self.subTest(path=path.relative_to(ROOT)):
                ast.parse(
                    path.read_text(encoding="utf-8"),
                    filename=str(path),
                    feature_version=(3, 9),
                )


if __name__ == "__main__":
    unittest.main()
