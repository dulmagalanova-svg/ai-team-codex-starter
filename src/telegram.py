"""Small, owner-only Telegram Bot API client."""

from __future__ import annotations

import json
import mimetypes
import secrets
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Iterable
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
    photo_file_id: str | None = None
    photo_file_size: int | None = None
    sender_id: int | None = None
    authorized: bool = True


class TelegramClient:
    def __init__(self, token: str, owner_id: int | Iterable[int],
                 request: Optional[Callable] = None,
                 download: Optional[Callable] = None, upload: Optional[Callable] = None,
                 include_unauthorized: bool = False):
        self._token = token
        if isinstance(owner_id, int):
            allowed_ids = {owner_id}
        else:
            allowed_ids = {int(value) for value in owner_id}
        if not allowed_ids or any(value <= 0 for value in allowed_ids):
            raise ValueError("allowed Telegram IDs must be positive integers")
        self.allowed_ids = frozenset(allowed_ids)
        self.owner_id = min(self.allowed_ids)
        self.include_unauthorized = include_unauthorized
        self._request = request or self._api_request
        self._download = download or self._download_file
        self._upload = upload or self._upload_document
        self._custom_upload = upload is not None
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
        authorized = (
            chat_id == sender_id
            and sender_id in self.allowed_ids
        )
        if not authorized:
            if not self.include_unauthorized:
                return None
            return Update(
                update_id=update_id,
                chat_id=chat_id,
                text="",
                sender_id=sender_id,
                authorized=False,
            )
        text = message.get("text")
        if isinstance(text, str) and text.strip():
            return Update(update_id, chat_id, text.strip(), sender_id=sender_id)
        voice = message.get("voice")
        file_id = voice.get("file_id") if isinstance(voice, dict) else None
        if isinstance(file_id, str) and file_id:
            return Update(update_id, chat_id, "", file_id, sender_id=sender_id)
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
                    sender_id=sender_id,
                )
        photos = message.get("photo")
        if isinstance(photos, list):
            valid = [item for item in photos if isinstance(item, dict) and item.get("file_id")]
            if valid:
                selected = max(
                    valid,
                    key=lambda item: (
                        item.get("file_size") or 0,
                        (item.get("width") or 0) * (item.get("height") or 0),
                    ),
                )
                caption = message.get("caption")
                return Update(
                    update_id=update_id,
                    chat_id=chat_id,
                    text=caption.strip() if isinstance(caption, str) else "",
                    photo_file_id=selected["file_id"],
                    photo_file_size=selected.get("file_size"),
                    sender_id=sender_id,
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

    def download_photo(self, file_id: str, destination: Path) -> None:
        self._download_by_id(file_id, destination)

    def _upload_document(self, path: Path, caption: str, chat_id: int | None = None) -> None:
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

        field("chat_id", str(chat_id if chat_id is not None else self.owner_id))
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

    def send_document(self, path: Path, caption: str = "", chat_id: int | None = None) -> None:
        if self._custom_upload and chat_id is None:
            self._upload(Path(path), caption)
        else:
            self._upload(Path(path), caption, chat_id)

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

    def send(self, text: str, chat_id: int | None = None) -> None:
        target = chat_id if chat_id is not None else self.owner_id
        for start in range(0, len(text), 4000):
            self._request(
                "sendMessage",
                {"chat_id": target, "text": text[start : start + 4000]},
            )
