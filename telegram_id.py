"""Find numeric Telegram IDs from a fresh bot without printing its token."""

from __future__ import annotations

import getpass
import json
import urllib.request

from src.config import BOT_TOKEN


def find_user_ids(payload: dict) -> list[int]:
    result = set()
    for update in payload.get("result", []):
        message = update.get("message", {})
        sender = message.get("from", {}).get("id")
        chat = message.get("chat", {}).get("id")
        if isinstance(sender, int) and sender > 0 and sender == chat:
            result.add(sender)
    return sorted(result)


def main() -> None:
    print("Сначала отправьте /start своему новому боту в Telegram.")
    token = getpass.getpass("BOT_TOKEN от BotFather (ввод скрыт): ").strip()
    if not BOT_TOKEN.fullmatch(token):
        raise SystemExit("Ошибка: BOT_TOKEN имеет неверный формат")
    with urllib.request.urlopen(
        f"https://api.telegram.org/bot{token}/getUpdates", timeout=20
    ) as response:
        ids = find_user_ids(json.load(response))
    if not ids:
        raise SystemExit("ID не найден. Отправьте боту /start и повторите.")
    print("Найден Telegram ID:", ", ".join(map(str, ids)))


if __name__ == "__main__":
    main()
