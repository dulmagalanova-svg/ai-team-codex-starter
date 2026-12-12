"""Groq Whisper adapter for owner voice messages."""

from __future__ import annotations

import json
import mimetypes
import urllib.request
import uuid
from pathlib import Path
from typing import Callable


MODEL = "whisper-large-v3-turbo"


def _multipart_request(api_key: str, path: Path, model: str) -> dict:
    boundary = f"----codexvoice{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{model}\r\n".encode(),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
            f"filename=\"{path.name}\"\r\nContent-Type: {mime}\r\n\r\n"
        ).encode(),
        path.read_bytes(),
        f"\r\n--{boundary}--\r\n".encode(),
    ]
    request = urllib.request.Request(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        data=b"".join(parts),
        headers={
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "ai-marketer-mini-starter/1.0",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.load(response)


class GroqTranscriber:
    def __init__(self, api_key: str, request: Callable = _multipart_request):
        self.api_key = api_key
        self._request = request

    def transcribe(self, path: Path) -> str:
        payload = self._request(self.api_key, Path(path), MODEL)
        text = payload.get("text") if isinstance(payload, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("Groq returned an empty transcript")
        return text.strip()
