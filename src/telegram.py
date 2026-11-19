"""Small, owner-only Telegram Bot API client."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass(frozen=True)
class Update:
    update_id: int
    chat_id: int
    text: str


class TelegramClient:
    def __init__(self, token: str, owner_id: int, request: Optional[Callable] = None):
        self._token = token
        self.owner_id = owner_id
        self._request = request or self._api_request
        self.next_offset = 0

    def _api_request(self, method: str, params: dict) -> dict:
        data = urllib.parse.urlencode(params).encode("utf-8")
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{self._token}/{method}", data=data
        )
        with urllib.request.urlopen(request, timeout=35) as response:
            payload = json.load(response)
        if not payload.get("ok"):
            raise RuntimeError(f"Telegram API rejected {method}")
        return payload

    def parse_update(self, raw: dict) -> Optional[Update]:
        try:
            update_id = raw["update_id"]
            message = raw["message"]
            chat_id = message["chat"]["id"]
            sender_id = message["from"]["id"]
            text = message["text"]
        except (KeyError, TypeError):
            return None
        if not isinstance(update_id, int) or not isinstance(text, str) or not text.strip():
            return None
        if chat_id != self.owner_id or sender_id != self.owner_id:
            return None
        return Update(update_id, chat_id, text.strip())

    def poll(self, offset: int) -> list[Update]:
        payload = self._request(
            "getUpdates",
            {
                "offset": offset,
                "timeout": 20,
                "allowed_updates": json.dumps(["message"]),
            },
        )
        raw_updates = payload.get("result", [])
        ids = [raw.get("update_id") for raw in raw_updates if isinstance(raw.get("update_id"), int)]
        self.next_offset = max(ids, default=offset - 1) + 1
        return [update for raw in raw_updates if (update := self.parse_update(raw))]

    def send(self, text: str) -> None:
        for start in range(0, len(text), 4000):
            self._request(
                "sendMessage",
                {"chat_id": self.owner_id, "text": text[start : start + 4000]},
            )
