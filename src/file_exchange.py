"""Safe file exchange boundaries for Telegram and the Codex workspace."""

from __future__ import annotations

import re
import uuid
from pathlib import Path


MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_RETURNED_FILES = 5
ALLOWED_INPUT_SUFFIXES = {
    ".zip", ".mp4", ".mov", ".webm", ".mkv", ".mp3", ".m4a", ".ogg",
    ".oga", ".opus", ".wav", ".flac", ".aac",
    ".csv", ".doc", ".docx", ".html", ".htm", ".json", ".md", ".odt",
    ".ods", ".odp", ".pdf", ".ppt", ".pptx", ".rtf", ".txt", ".xls",
    ".xlsx", ".xml", ".yaml", ".yml",
}
RESERVED_NAMES = {".env", "agents.md"}
SEND_FILE_MARKER = re.compile(r"\[\[SEND_FILE:([^\]\r\n]+)\]\]")


class FileExchangeError(ValueError):
    """Raised when an incoming or outgoing file crosses a safety boundary."""


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def safe_input_name(value: str | None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FileExchangeError("document name is missing")
    name = Path(value.replace("\\", "/")).name.strip()
    if not name or name in {".", ".."}:
        raise FileExchangeError("document name is invalid")
    if name.lower() in RESERVED_NAMES or name.startswith("."):
        raise FileExchangeError("reserved document name")
    if any(ord(character) < 32 for character in name):
        raise FileExchangeError("document name contains control characters")
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_INPUT_SUFFIXES:
        raise FileExchangeError("document type is not allowed")
    cleaned = re.sub(r"[^\w.()\- ]", "_", name, flags=re.UNICODE).strip(" .")
    if not cleaned:
        raise FileExchangeError("document name is invalid")
    return cleaned[:160]


def prepare_inbox_path(workspace: Path, original_name: str | None) -> Path:
    workspace = Path(workspace).resolve()
    name = safe_input_name(original_name)
    inbox = workspace / "inbox"
    if inbox.is_symlink():
        raise FileExchangeError("invalid inbox")
    inbox.mkdir(parents=True, exist_ok=True, mode=0o700)
    inbox.chmod(0o700)
    return inbox / f"{uuid.uuid4().hex[:12]}-{name}"


def check_file_size(size: int | None) -> None:
    if size is not None and (not isinstance(size, int) or size < 0):
        raise FileExchangeError("document size is invalid")
    if size is not None and size > MAX_FILE_BYTES:
        raise FileExchangeError("document is too large")


def extract_send_files(answer: str) -> tuple[str, list[str]]:
    markers = [match.strip() for match in SEND_FILE_MARKER.findall(answer)]
    if len(markers) > MAX_RETURNED_FILES:
        markers = markers[:MAX_RETURNED_FILES]
    clean = SEND_FILE_MARKER.sub("", answer)
    clean = "\n".join(line.rstrip() for line in clean.splitlines()).strip()
    return clean, markers


def resolve_outbox_file(workspace: Path, marker: str) -> Path:
    workspace = Path(workspace).resolve()
    relative = Path(marker.strip())
    if relative.is_absolute() or not relative.parts or relative.parts[0] != "outbox":
        raise FileExchangeError("only outbox files can be returned")
    if any(part in {"", ".", ".."} for part in relative.parts):
        raise FileExchangeError("unsafe outbox path")
    candidate = workspace / relative
    current = workspace
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise FileExchangeError("outbox symlinks are not allowed")
    try:
        resolved = candidate.resolve(strict=True)
    except (FileNotFoundError, RuntimeError) as error:
        raise FileExchangeError("outbox file does not exist") from error
    outbox = (workspace / "outbox").resolve(strict=False)
    if not _inside(resolved, outbox) or not resolved.is_file():
        raise FileExchangeError("unsafe outbox file")
    if resolved.name.lower() in RESERVED_NAMES or resolved.name.startswith("."):
        raise FileExchangeError("reserved outbox file")
    if '"' in resolved.name or any(ord(character) < 32 for character in resolved.name):
        raise FileExchangeError("unsafe outbox file name")
    check_file_size(resolved.stat().st_size)
    return resolved
