"""Non-mutating checks for the student installation."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from src.config import ConfigError, load_config, load_env_file
from src.sandbox import bubblewrap_ready


def main() -> int:
    root = Path(__file__).resolve().parent
    load_env_file(root / ".env")
    checks = []
    checks.append(("Python 3", True))
    checks.append(("Bubblewrap для безопасной записи найден", bubblewrap_ready()))
    codex = shutil.which("codex")
    checks.append(("Codex CLI найден", bool(codex)))
    authenticated = False
    if codex:
        result = subprocess.run([codex, "login", "status"], capture_output=True, text=True, timeout=20)
        authenticated = result.returncode == 0
    checks.append(("Вход в Codex выполнен", authenticated))
    try:
        config = load_config()
        checks.append(("Конфигурация безопасна", True))
        checks.append(("Карточка AGENTS.md найдена", (config.workspace / "AGENTS.md").is_file()))
    except ConfigError:
        checks.append(("Конфигурация безопасна", False))
    for label, ok in checks:
        print(("OK  " if ok else "FAIL"), label)
    print("Секретные значения не выводились.")
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
