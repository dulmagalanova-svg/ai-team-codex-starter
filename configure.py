"""Interactive, local-only configurator. It never prints the bot token."""

from __future__ import annotations

import getpass
import os
from pathlib import Path

from src.config import BOT_TOKEN, validate_agent_name


ROOT = Path(__file__).resolve().parent


def main() -> None:
    env = ROOT / ".env"
    if env.exists() or env.is_symlink():
        print("Файл .env уже есть. Настройки не изменены. Запустите doctor.py.")
        return
    name = validate_agent_name(input("Имя агента латиницей (например, mira): ").strip())
    owner = input("Ваш numeric Telegram ID: ").strip()
    if not owner.isdigit() or int(owner) <= 0:
        raise SystemExit("Ошибка: Telegram ID должен состоять только из цифр")
    token = getpass.getpass("BOT_TOKEN от BotFather (ввод скрыт): ").strip()
    if not BOT_TOKEN.fullmatch(token):
        raise SystemExit("Ошибка: BOT_TOKEN имеет неверный формат")

    workspace = ROOT / "agent-workspace"
    state = ROOT / ".state"
    attachments = state / "attachments"
    workspace.mkdir(exist_ok=True)
    state.mkdir(exist_ok=True, mode=0o700)
    attachments.mkdir(exist_ok=True, mode=0o700)
    card = workspace / "AGENTS.md"
    if not card.exists():
        card.write_text((ROOT / "templates" / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")

    content = "\n".join(
        [
            f"AGENT_NAME={name}",
            f"TELEGRAM_BOT_TOKEN={token}",
            f"TELEGRAM_OWNER_ID={owner}",
            f"AGENT_WORKSPACE={workspace}",
            f"AGENT_STATE_DIR={state}",
            f"AGENT_ATTACHMENTS_DIR={attachments}",
            "",
        ]
    )
    temporary = ROOT / ".env.tmp"
    temporary.write_text(content, encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, env)
    print("Настройка сохранена локально. Токен не показан и не попадёт в Git.")


if __name__ == "__main__":
    main()
