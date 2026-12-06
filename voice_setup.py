"""Add or rotate the Groq key without printing it."""

from __future__ import annotations

import getpass
import os
from pathlib import Path


def save_groq_key(path: Path, key: str) -> None:
    if not key.startswith("gsk_") or len(key) < 12 or "\n" in key or "\r" in key:
        raise ValueError("GROQ_API_KEY has an invalid format")
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines = [line for line in lines if not line.startswith("GROQ_API_KEY=")]
    lines.append(f"GROQ_API_KEY={key}")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def main() -> None:
    key = getpass.getpass("GROQ_API_KEY (ввод скрыт): ").strip()
    try:
        save_groq_key(Path(__file__).resolve().parent / ".env", key)
    except ValueError as error:
        raise SystemExit(f"Ошибка: {error}") from error
    print("Голосовые настроены. Ключ сохранён локально и не показан.")


if __name__ == "__main__":
    main()
