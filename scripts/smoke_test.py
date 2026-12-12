#!/usr/bin/env python3
"""Offline end-to-end smoke of start, text, voice, denial and restart state."""

from __future__ import annotations

import tempfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.multitenant import MultiUserRuntime, UserStore
from src.telegram import Update


class Telegram:
    def __init__(self, updates):
        self.updates = updates
        self.sent = []
        self.next_offset = 0

    def poll(self, offset):
        selected = [item for item in self.updates if item.update_id >= offset]
        self.next_offset = max((item.update_id for item in selected), default=offset - 1) + 1
        return selected

    def send(self, text, chat_id=None):
        self.sent.append((chat_id, text))

    def download_voice(self, _file_id, destination):
        destination.write_bytes(b"voice")


class Codex:
    def ask(self, text, _history):
        return "Черновик: " + text[:80]


class Voice:
    def transcribe(self, _path):
        return "Сделай пост из голосовой идеи"


def require(condition, label):
    if not condition:
        raise RuntimeError(label)
    print(f"PASS {label}")


def main() -> int:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        card = root / "AGENTS.md"
        card.write_text("Ты AI-маркетолог.", encoding="utf-8")
        store = UserStore(root / "data", {101: "owner"}, card)
        first_updates = [
            Update(1, 101, "/start", sender_id=101),
            Update(2, 101, "/post новая услуга", sender_id=101),
            Update(3, 101, "", voice_file_id="voice", sender_id=101),
            Update(4, 999, "чужой", sender_id=999, authorized=False),
        ]
        telegram = Telegram(first_updates)
        first = MultiUserRuntime(
            telegram, lambda _workspace: Codex(), store, root / "offset", transcriber=Voice()
        )
        require(first.tick() == 4, "start + text + voice + deny processed")
        require(any("готов" in text.lower() for _, text in telegram.sent), "/start answered")
        require(any("голосовой" in text.lower() for _, text in telegram.sent), "voice reached content task")
        require(any(chat == 999 and "нет доступа" in text.lower() for chat, text in telegram.sent), "unauthorized ID denied")
        require(not (root / "data/users/999").exists(), "unauthorized storage not created")

        after_restart = Telegram([Update(5, 101, "/reels новая тема", sender_id=101)])
        second = MultiUserRuntime(
            after_restart, lambda _workspace: Codex(), store, root / "offset", transcriber=Voice()
        )
        require(second.tick() == 1, "new runtime resumes from persisted offset")
        require(any("ровно 5" in text for _, text in after_restart.sent), "answer works after simulated reboot")
    print("OFFLINE_SMOKE=PASS")
    print("LIVE_CLEAN_UBUNTU_SMOKE=NOT_RUN")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
