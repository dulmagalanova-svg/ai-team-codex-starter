"""Fail-closed environment configuration for one Telegram agent."""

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
    owner_id: int
    workspace: Path
    state_dir: Path
    attachments_dir: Path
    groq_api_key: str | None
    google_workspace_enabled: bool = False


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
    try:
        owner_id = int(_required("TELEGRAM_OWNER_ID"))
    except ValueError as error:
        raise ConfigError("TELEGRAM_OWNER_ID must be a positive integer") from error
    if owner_id <= 0:
        raise ConfigError("TELEGRAM_OWNER_ID must be a positive integer")
    enabled = os.environ.get("GOOGLE_WORKSPACE_ENABLED", "0")
    if enabled not in ("0", "1"):
        raise ConfigError("GOOGLE_WORKSPACE_ENABLED must be 0 or 1")
    return Config(
        agent_name=agent_name,
        telegram_token=token,
        owner_id=owner_id,
        workspace=_absolute_path("AGENT_WORKSPACE"),
        state_dir=_absolute_path("AGENT_STATE_DIR"),
        attachments_dir=_absolute_path("AGENT_ATTACHMENTS_DIR"),
        groq_api_key=os.environ.get("GROQ_API_KEY") or None,
        google_workspace_enabled=enabled == "1",
    )
