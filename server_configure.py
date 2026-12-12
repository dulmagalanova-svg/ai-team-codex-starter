#!/usr/bin/env python3
"""Create the protected server configuration without echoing secrets."""

from __future__ import annotations

import getpass
import os
import pwd
from pathlib import Path

from src.config import BOT_TOKEN


ENV_PATH = Path("/etc/ai-marketer-agent/agent.env")
DATA_ROOT = Path("/var/lib/ai-marketer-agent")
SERVICE_USER = "ai-marketer"


class ConfigInputError(ValueError):
    pass


def _one_line(name: str, value: str) -> str:
    if any(character in value for character in ("\n", "\r", "\x00")):
        raise ConfigInputError(f"{name} содержит недопустимые символы")
    return value


def parse_allowed_ids(value: str) -> tuple[int, ...]:
    parts = [part.strip() for part in value.split(",")]
    if not parts or any(not part.isdigit() or int(part) <= 0 for part in parts):
        raise ConfigInputError("Telegram ID должны быть положительными числами через запятую")
    result = tuple(int(part) for part in parts)
    if len(set(result)) != len(result):
        raise ConfigInputError("Telegram ID не должны повторяться")
    return result


def render_env(bot_token: str, allowed_ids: str, groq_api_key: str) -> str:
    token = _one_line("BOT_TOKEN", bot_token.strip())
    if not BOT_TOKEN.fullmatch(token):
        raise ConfigInputError("BOT_TOKEN имеет неверный формат")
    ids = parse_allowed_ids(allowed_ids)
    groq = _one_line("GROQ_API_KEY", groq_api_key.strip())
    if not groq.startswith("gsk_") or len(groq) < 12:
        raise ConfigInputError("GROQ_API_KEY обязателен для голосовых и должен начинаться с gsk_")
    return "\n".join(
        (
            "AGENT_NAME=ai-marketer",
            f"TELEGRAM_BOT_TOKEN={token}",
            "TELEGRAM_ALLOWED_IDS=" + ",".join(str(item) for item in ids),
            f"AGENT_DATA_ROOT={DATA_ROOT}",
            f"CODEX_BIN=/home/{SERVICE_USER}/.local/bin/codex",
            f"GROQ_API_KEY={groq}",
        )
    ) + "\n"


def write_env(path: Path, content: str) -> None:
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"конфигурация уже существует: {path}")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(content)
        os.replace(temporary, path)
        path.chmod(0o600)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        print("ОШИБКА: запустите настройку от root через установщик.")
        return 1
    if ENV_PATH.exists():
        print(f"ОШИБКА: {ENV_PATH} уже существует; автоматическая перезапись запрещена.")
        return 1
    try:
        token = getpass.getpass("BOT_TOKEN от BotFather (ввод скрыт): ")
        allowed = input(
            "Разрешённые Telegram user_id через запятую (первый — владелец): "
        ).strip()
        groq = getpass.getpass("GROQ_API_KEY для голосовых (ввод скрыт): ")
        write_env(ENV_PATH, render_env(token, allowed, groq))
        account = pwd.getpwnam(SERVICE_USER)
        os.chown(ENV_PATH, account.pw_uid, account.pw_gid)
    except (ConfigInputError, FileExistsError, KeyError) as error:
        print(f"ОШИБКА: {error}")
        return 1
    print("Конфигурация сохранена с правами 600. Секреты не показаны.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
