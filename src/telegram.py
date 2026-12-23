"""Small, owner-only Telegram Bot API client."""

from __future__ import annotations

import json
import mimetypes
import secrets
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


@dataclass(frozen=True)
class Update:
    update_id: int
    chat_id: int
    text: str
    voice_file_id: str | None = None
    document_file_id: str | None = None
    document_file_name: str | None = None
    document_mime_type: str | None = None
    document_file_size: int | None = None


class TelegramClient:
    def __init__(self, token: str, owner_id: int, request: Optional[Callable] = None,
                 download: Optional[Callable] = None, upload: Optional[Callable] = None):
        self._token = token
        self.owner_id = owner_id
        self._request = request or self._api_request
        self._download = download or self._download_file
        self._upload = upload or self._upload_document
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
        except (KeyError, TypeError):
            return None
        if not isinstance(update_id, int):
            return None
        if chat_id != self.owner_id or sender_id != self.owner_id:
            return None
        text = message.get("text")
        if isinstance(text, str) and text.strip():
            if text.strip().startswith(('/site','/doctor')) and any(
                k in message for k in ('forward_origin','forward_date','via_bot','forward_from')):
                return None
            return Update(update_id, chat_id, text.strip())
        voice = message.get("voice")
        file_id = voice.get("file_id") if isinstance(voice, dict) else None
        if isinstance(file_id, str) and file_id:
            return Update(update_id, chat_id, "", file_id)
        document = message.get("document")
        if isinstance(document, dict):
            document_id = document.get("file_id")
            if isinstance(document_id, str) and document_id:
                caption = message.get("caption")
                return Update(
                    update_id=update_id,
                    chat_id=chat_id,
                    text=caption.strip() if isinstance(caption, str) else "",
                    document_file_id=document_id,
                    document_file_name=document.get("file_name"),
                    document_mime_type=document.get("mime_type"),
                    document_file_size=document.get("file_size"),
                )
        return None

    def _download_file(self, remote_path: str, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        url = f"https://api.telegram.org/file/bot{self._token}/{remote_path}"
        with urllib.request.urlopen(url, timeout=60) as response, destination.open("wb") as stream:
            total = 0
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 20 * 1024 * 1024:
                    raise RuntimeError("Telegram file exceeds the safe size limit")
                stream.write(chunk)

    def download_voice(self, file_id: str, destination: Path) -> None:
        self._download_by_id(file_id, destination)

    def _download_by_id(self, file_id: str, destination: Path) -> None:
        payload = self._request("getFile", {"file_id": file_id})
        try:
            remote_path = payload["result"]["file_path"]
        except (KeyError, TypeError) as error:
            raise RuntimeError("Telegram could not resolve the voice file") from error
        if not isinstance(remote_path, str) or not remote_path:
            raise RuntimeError("Telegram returned an invalid file path")
        self._download(remote_path, destination)

    def download_document(self, file_id: str, destination: Path) -> None:
        self._download_by_id(file_id, destination)

    def _upload_document(self, path: Path, caption: str) -> None:
        path = Path(path)
        boundary = "----CodexAgent" + secrets.token_hex(16)
        mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        parts = []

        def field(name: str, value: str) -> None:
            parts.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                    f"{value}\r\n"
                ).encode("utf-8")
            )

        field("chat_id", str(self.owner_id))
        if caption:
            field("caption", caption[:1024])
        header = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="document"; filename="{path.name}"\r\n'
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode("utf-8")
        body = b"".join(parts) + header + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{self._token}/sendDocument",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            payload = json.load(response)
        if not payload.get("ok"):
            raise RuntimeError("Telegram API rejected sendDocument")

    def send_document(self, path: Path, caption: str = "") -> None:
        self._upload(Path(path), caption)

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
