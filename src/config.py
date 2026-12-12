"""Fail-closed environment configuration for the AI marketer starter."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path


AGENT_NAME = re.compile(r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$")
BOT_TOKEN = re.compile(r"^[1-9][0-9]{4,}:[A-Za-z0-9_-]{10,}$")


class ConfigError(ValueError):
    """Raised when the runtime cannot start safely."""


@dataclass(frozen=True)
class Config:
    agent_name: str
    telegram_token: str
    allowed_ids: tuple[int, ...]
    data_root: Path
    codex_bin: str
    groq_api_key: str | None

    @property
    def owner_id(self) -> int:
        return self.allowed_ids[0]


def load_env_file(path: Path) -> None:
    """Load a small KEY=VALUE file without shell evaluation."""
    if not path.exists():
        return
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigError(f"invalid env line: {number}")
        key, value = line.split("=", 1)
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            raise ConfigError(f"invalid env key on line: {number}")
        os.environ.setdefault(key, value)


def validate_agent_name(value: str) -> str:
    if not AGENT_NAME.fullmatch(value):
        raise ConfigError("agent name must contain ASCII letters, digits and dashes")
    return value


def _required(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise ConfigError(f"missing required setting: {name}")
    return value


def _absolute_path(name: str) -> Path:
    raw = _required(name)
    path = Path(raw)
    if not path.is_absolute():
        raise ConfigError(f"{name} must be an absolute path")
    return path.resolve(strict=False)


def load_config() -> Config:
    agent_name = validate_agent_name(_required("AGENT_NAME"))
    token = _required("TELEGRAM_BOT_TOKEN")
    if not BOT_TOKEN.fullmatch(token):
        raise ConfigError("TELEGRAM_BOT_TOKEN has an invalid format")
    raw_ids = [part.strip() for part in _required("TELEGRAM_ALLOWED_IDS").split(",")]
    if not raw_ids or any(not part.isdigit() or int(part) <= 0 for part in raw_ids):
        raise ConfigError("TELEGRAM_ALLOWED_IDS must contain positive integers")
    allowed_ids = tuple(int(part) for part in raw_ids)
    if len(set(allowed_ids)) != len(allowed_ids):
        raise ConfigError("TELEGRAM_ALLOWED_IDS must not contain duplicates")
    return Config(
        agent_name=agent_name,
        telegram_token=token,
        allowed_ids=allowed_ids,
        data_root=_absolute_path("AGENT_DATA_ROOT"),
        codex_bin=os.environ.get("CODEX_BIN") or "codex",
        groq_api_key=os.environ.get("GROQ_API_KEY") or None,
    )
