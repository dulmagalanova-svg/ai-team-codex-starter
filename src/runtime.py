"""Polling loop with minimal persistent conversation state."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path


class Runtime:
    def __init__(self, telegram, codex, state_dir: Path):
        self.telegram = telegram
        self.codex = codex
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.offset_file = self.state_dir / "offset.txt"
        self.history_file = self.state_dir / "history.jsonl"

    def _offset(self) -> int:
        try:
            return int(self.offset_file.read_text(encoding="utf-8").strip())
        except (FileNotFoundError, ValueError):
            return 0

    def _write_offset(self, value: int) -> None:
        temporary = self.offset_file.with_suffix(".tmp")
        temporary.write_text(str(value), encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.offset_file)

    def _history(self) -> list[dict]:
        try:
            lines = self.history_file.read_text(encoding="utf-8").splitlines()[-24:]
        except FileNotFoundError:
            return []
        result = []
        for line in lines:
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    result.append(item)
            except json.JSONDecodeError:
                continue
        return result

    def _remember(self, role: str, text: str) -> None:
        with self.history_file.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"role": role, "text": text}, ensure_ascii=False) + "\n")
        os.chmod(self.history_file, 0o600)

    def tick(self) -> int:
        processed = 0
        starting_offset = self._offset()
        updates = self.telegram.poll(starting_offset)
        if not updates and getattr(self.telegram, "next_offset", starting_offset) > starting_offset:
            self._write_offset(self.telegram.next_offset)
        for update in updates:
            if update.text.split(maxsplit=1)[0].lower() == "/start":
                answer = "Агент готов. Напишите задачу обычным сообщением."
            else:
                try:
                    answer = self.codex.ask(update.text, self._history())
                except Exception:
                    answer = "Не удалось обработать запрос. Проверьте подключение Codex и повторите."
            self.telegram.send(answer)
            self._remember("user", update.text)
            self._remember("assistant", answer)
            self._write_offset(update.update_id + 1)
            processed += 1
        return processed

    def run_forever(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:
                time.sleep(5)
