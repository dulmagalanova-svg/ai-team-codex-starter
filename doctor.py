"""Non-mutating checks for the student installation."""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from pathlib import Path

from src.compat import is_supported_python
from src.config import ConfigError, load_config, load_env_file
from src.sandbox import bubblewrap_ready


def main() -> int:
    root = Path(__file__).resolve().parent
    env = root / ".env"
    checks = [("Python 3.9+", is_supported_python(sys.version_info))]
    if platform.system() == "Linux":
        checks.append(("Bubblewrap для безопасной записи найден", bubblewrap_ready()))
    codex = shutil.which("codex")
    checks.append(("Codex CLI найден", bool(codex)))
    authenticated = False
    if codex:
        try:
            result = subprocess.run([codex, "login", "status"], capture_output=True, timeout=20)
            authenticated = result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            pass
    checks.append(("Вход в Codex выполнен", authenticated))
    try:
        load_env_file(env)
        config = load_config()
        checks.append(("Конфигурация безопасна", True))
        checks.append(("Карточка AGENTS.md найдена", (config.workspace / "AGENTS.md").is_file()))
    except (ConfigError, OSError, UnicodeError):
        hint = "Проверьте .env локально, не отправляйте его в чат." if env.exists() else (
            "Нет .env. Запустите py -3 .\\configure.py" if platform.system() == "Windows"
            else "Нет .env. Запустите python3 configure.py"
        )
        checks.append(("Конфигурация не прошла проверку. " + hint, False))
    for label, ok in checks:
        print(("OK  " if ok else "FAIL"), label)
    print("Секретные значения не выводились.")
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
