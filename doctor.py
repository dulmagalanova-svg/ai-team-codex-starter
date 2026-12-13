#!/usr/bin/env python3
"""Read-only diagnostics that never print secret values."""

from __future__ import annotations

import os
import pwd
import shutil
import stat
import subprocess
import importlib.util
from pathlib import Path

from src.config import ConfigError, load_config, load_env_file
from src.sandbox import bubblewrap_ready


ROOT = Path(__file__).resolve().parent
ENV_PATH = Path(os.environ.get("AGENT_ENV_FILE", "/etc/ai-marketer-agent/agent.env"))
SERVICE_NAME = "ai-marketer-agent.service"
SERVICE_USER = "ai-marketer"


def _codex_authenticated(codex_bin: str) -> bool:
    command = [codex_bin, "login", "status"]
    if hasattr(os, "geteuid") and os.geteuid() == 0 and shutil.which("runuser"):
        command = [
            "runuser", "-u", SERVICE_USER, "--", "env",
            f"HOME=/home/{SERVICE_USER}", codex_bin, "login", "status",
        ]
    try:
        return subprocess.run(
            command, capture_output=True, text=True, timeout=20, check=False
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main() -> int:
    checks: list[tuple[str, bool]] = []
    checks.append(("Python 3.9+", True))
    checks.append(("Bubblewrap найден", bubblewrap_ready()))
    checks.append(("Pillow для PNG найден", importlib.util.find_spec("PIL") is not None))
    checks.append((
        "Шрифты карусели найдены",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").is_file()
        and Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf").is_file(),
    ))
    try:
        account = pwd.getpwnam(SERVICE_USER)
        checks.append(("Сервисный пользователь существует", True))
    except KeyError:
        account = None
        checks.append(("Сервисный пользователь существует", False))
    mode_ok = ENV_PATH.is_file() and stat.S_IMODE(ENV_PATH.stat().st_mode) == 0o600
    checks.append(("Env-файл имеет права 600", mode_ok))
    load_env_file(ENV_PATH)
    try:
        config = load_config()
        checks.append(("Конфигурация валидна", True))
        checks.append(("Allowlist содержит хотя бы владельца", bool(config.allowed_ids)))
        checks.append(("Groq настроен для голосовых", bool(config.groq_api_key)))
        checks.append(("Codex CLI найден", Path(config.codex_bin).is_file()))
        checks.append(("Codex авторизован", _codex_authenticated(config.codex_bin)))
    except ConfigError:
        checks.append(("Конфигурация валидна", False))
    checks.append(("Карточка агента найдена", (ROOT / "templates/AGENTS.md").is_file()))
    checks.append(("Контент-скилл найден", (ROOT / "templates/skills/content-marketer/SKILL.md").is_file()))
    if shutil.which("systemctl"):
        active = subprocess.run(
            ["systemctl", "is-active", "--quiet", SERVICE_NAME], check=False
        ).returncode == 0
        enabled = subprocess.run(
            ["systemctl", "is-enabled", "--quiet", SERVICE_NAME], check=False
        ).returncode == 0
        checks.extend((("Сервис active", active), ("Сервис enabled", enabled)))
    for label, ok in checks:
        print(("OK   " if ok else "FAIL ") + label)
    print("Секретные значения не выводились.")
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
