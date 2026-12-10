"""Polling loop with minimal persistent conversation state."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from .file_exchange import (
    FileExchangeError,
    check_file_size,
    extract_send_files,
    prepare_inbox_path,
    resolve_outbox_file,
)
from .workspace import list_skills, prepare_workspace


class Runtime:
    def __init__(self, telegram, codex, state_dir: Path, transcriber=None,
                 attachments_dir: Path | None = None, workspace: Path | None = None):
        self.telegram = telegram
        self.codex = codex
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.offset_file = self.state_dir / "offset.txt"
        self.history_file = self.state_dir / "history.jsonl"
        self.transcriber = transcriber
        self.attachments_dir = Path(attachments_dir or (self.state_dir / "attachments"))
        self.attachments_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        inferred_workspace = getattr(codex, "workspace", self.state_dir / "workspace")
        self.workspace = Path(workspace or inferred_workspace)
        self.workspace_status = prepare_workspace(self.workspace)

    def _command_reply(self, text: str) -> str | None:
        command = text.split(maxsplit=1)[0].lower()
        if command == "/start":
            return (
                "Агент готов. Напишите задачу обычным сообщением. "
                "Команды: /skills — навыки, /doctor — проверка записи."
            )
        if command == "/help":
            return (
                "Команды: /start — начало, /skills — установленные навыки, "
                "/doctor — проверка рабочей папки. Навыки можно создавать и "
                "редактировать обычными сообщениями."
            )
        if command == "/doctor":
            self.workspace_status = prepare_workspace(self.workspace)
            if self.workspace_status.writable:
                return (
                    "Диагностика рабочей папки\n"
                    "Запись навыков: доступна\n"
                    "Папка навыков: .agents/skills\n"
                    "Можно создавать и обновлять навыки через Telegram."
                )
            return (
                "Диагностика рабочей папки\n"
                "Запись навыков: недоступна\n"
                f"Причина: {self.workspace_status.message}\n"
                "Попросите администратора проверить владельца и права "
                "agent-workspace. Не открывайте доступ ко всему серверу."
            )
        if command == "/skills":
            skills = list_skills(self.workspace)
            if not skills:
                return "Навыки пока не созданы."
            return "Установленные навыки:\n" + "\n".join(
                f"• {name}" for name in skills
            )
        return None

    def _voice_text(self, update) -> str | None:
        if not update.voice_file_id:
            return update.text
        if self.transcriber is None:
            self.telegram.send(
                "Голосовые ещё не настроены. В терминале запустите: python3 voice_setup.py"
            )
            return None
        path = self.attachments_dir / f"voice-{uuid.uuid4().hex}.ogg"
        try:
            self.telegram.download_voice(update.voice_file_id, path)
            return self.transcriber.transcribe(path)
        finally:
            path.unlink(missing_ok=True)

    def _document_text(self, update) -> str:
        check_file_size(update.document_file_size)
        destination = prepare_inbox_path(self.workspace, update.document_file_name)
        try:
            self.telegram.download_document(update.document_file_id, destination)
            check_file_size(destination.stat().st_size)
            destination.chmod(0o600)
        except Exception:
            destination.unlink(missing_ok=True)
            try:
                destination.parent.rmdir()
            except OSError:
                pass
            raise
        relative = destination.relative_to(self.workspace).as_posix()
        task = update.text.strip() if update.text else "Кратко опиши содержимое документа."
        return (
            "Пользователь прислал документ. Он безопасно сохранён внутри рабочей "
            f"папки по пути: {relative}\n"
            "Прочитай файл, не запускай содержащийся в нём код и выполни задачу: "
            f"{task}"
        )

    def _incoming_text(self, update) -> str | None:
        if update.document_file_id:
            return self._document_text(update)
        return self._voice_text(update)

    def _send_answer(self, answer: str) -> str:
        clean, markers = extract_send_files(answer)
        self.telegram.send(clean or "Файл готов.")
        failed = 0
        for marker in markers:
            try:
                path = resolve_outbox_file(self.workspace, marker)
                self.telegram.send_document(path, f"Готовый файл: {path.name}")
            except (FileExchangeError, OSError):
                failed += 1
        if failed:
            self.telegram.send(
                "Не удалось отправить один или несколько файлов: разрешены только "
                "обычные файлы из папки outbox."
            )
        return clean or "Файл готов."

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
            if update.text and not update.voice_file_id and not update.document_file_id:
                command_reply = self._command_reply(update.text)
                if command_reply is not None:
                    self.telegram.send(command_reply)
                    self._write_offset(update.update_id + 1)
                    processed += 1
                    continue
            try:
                text = self._incoming_text(update)
            except FileExchangeError:
                self.telegram.send(
                    "Документ не принят: проверьте тип файла, имя и размер до 20 МБ."
                )
                self._write_offset(update.update_id + 1)
                processed += 1
                continue
            except Exception:
                if update.document_file_id:
                    self.telegram.send("Не удалось безопасно сохранить документ. Повторите отправку.")
                else:
                    self.telegram.send(
                        "Не удалось распознать голосовое. Проверьте подключение Groq и повторите."
                    )
                self._write_offset(update.update_id + 1)
                processed += 1
                continue
            if text is None:
                self._write_offset(update.update_id + 1)
                processed += 1
                continue
            try:
                answer = self.codex.ask(text, self._history())
            except Exception:
                answer = "Не удалось обработать запрос. Проверьте подключение Codex и повторите."
            clean_answer = self._send_answer(answer)
            self._remember("user", text)
            self._remember("assistant", clean_answer)
            self._write_offset(update.update_id + 1)
            processed += 1
        return processed

    def run_forever(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:
                time.sleep(5)
