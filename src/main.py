"""CLI entry point."""

from __future__ import annotations

import os
import logging
from pathlib import Path

from .codex import CodexRunner
from .config import load_config, load_env_file
from .multitenant import MultiUserRuntime, UserStore
from .telegram import TelegramClient
from .voice import GroqTranscriber


def main() -> None:
    default_env = Path("/etc/ai-marketer-agent/agent.env")
    load_env_file(Path(os.environ.get("AGENT_ENV_FILE", default_env)))
    config = load_config()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    root = Path(__file__).resolve().parent.parent
    users = UserStore(
        root=config.data_root,
        roles={
            user_id: "owner" if index == 0 else "allowed"
            for index, user_id in enumerate(config.allowed_ids)
        },
        agent_card=root / "templates" / "AGENTS.md",
        skills_source=root / "templates" / "skills",
    )
    MultiUserRuntime(
        TelegramClient(
            config.telegram_token,
            config.allowed_ids,
            include_unauthorized=True,
        ),
        lambda workspace: CodexRunner(
            workspace=workspace,
            codex_bin=config.codex_bin,
        ),
        users,
        config.data_root / "system",
        transcriber=GroqTranscriber(config.groq_api_key) if config.groq_api_key else None,
    ).run_forever()


if __name__ == "__main__":
    main()
