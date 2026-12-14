"""Run real PS 5.1 entry points with an isolated fake bot, never live credentials."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    source = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "Мой агент"
        root.mkdir()
        (root / "tests").mkdir()
        (root / "src").mkdir()
        (root / "src/__init__.py").touch()
        for name in ("install.ps1", "start.ps1", "src/compat.py", "tests/test_compat.py"):
            shutil.copyfile(source / name, root / name)
        (root / "codex.cmd").write_text("@exit /b 0\n", encoding="ascii")
        (root / "configure.py").write_text(
            "from pathlib import Path\nPath('.env').open('x').close()\n", encoding="ascii")
        (root / "doctor.py").write_text(
            "from pathlib import Path\nassert Path('.env').is_file()\n", encoding="ascii")
        (root / "src/main.py").write_text(
            "from pathlib import Path\nPath('started').touch()\n", encoding="ascii")
        env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"])
        def run(script):
            return subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(root / script)],
                env=env, cwd=tmp, timeout=60, check=False).returncode
        assert run("start.ps1") != 0 and not (root / "started").exists()
        assert run("install.ps1") == 0 and (root / ".env").exists()
        (root / ".env").write_bytes(b"keep")
        assert run("install.ps1") == 0 and (root / ".env").read_bytes() == b"keep"
        assert not (root / "started").exists()
        assert run("start.ps1") == 0 and (root / "started").exists()


if __name__ == "__main__":
    main()
