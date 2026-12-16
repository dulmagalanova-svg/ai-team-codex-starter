"""CLI entry point."""

from __future__ import annotations

import os
from pathlib import Path

from .codex import CodexRunner
from .config import load_config, load_env_file
from .runtime import Runtime
from .telegram import TelegramClient
from .voice import GroqTranscriber


def main() -> None:
    load_env_file(Path(os.environ.get("AGENT_ENV_FILE", ".env")))
    config = load_config()
    Runtime(
        TelegramClient(config.telegram_token, config.owner_id),
        CodexRunner(config.workspace),
        config.state_dir,
        transcriber=GroqTranscriber(config.groq_api_key) if config.groq_api_key else None,
        attachments_dir=config.attachments_dir,
        workspace=config.workspace,
        google=config.google_workspace_enabled,
    ).run_forever()


if __name__ == "__main__":
    main()
