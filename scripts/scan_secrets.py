#!/usr/bin/env python3
"""Fail when the distributable tree contains likely secrets or client markers."""

from __future__ import annotations

import re
import sys
from pathlib import Path


SKIP_PARTS = {".git", "__pycache__"}
TEXT_SUFFIXES = {"", ".md", ".py", ".sh", ".txt", ".example", ".service"}
PATTERNS = {
    "Telegram bot token": re.compile(r"\b[1-9][0-9]{7,}:[A-Za-z0-9_-]{20,}\b"),
    "Groq API key": re.compile(r"\bgsk_[A-Za-z0-9_-]{20,}\b"),
    "generic secret key": re.compile(r"\b(?:sk|xai)-[A-Za-z0-9_-]{20,}\b"),
    "private key": re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"),
}
CLIENT_MARKERS = (
    "zori" + "kto",
    "зори" + "кто",
    "dul" + "ma",
    "дул" + "ма",
)
PUBLIC_REFERENCES = (
    "https://github.com/dulmagalanova-svg/ai-team-codex-starter.git",
    "dulmagalanova-svg/ai-team-codex-starter",
)


def findings(root: Path) -> list[str]:
    result: list[str] = []
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file() or any(part in SKIP_PARTS for part in path.parts):
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        relative = path.relative_to(root)
        folded = text.casefold()
        marker_text = folded
        for reference in PUBLIC_REFERENCES:
            marker_text = marker_text.replace(reference.casefold(), "")
        for marker in CLIENT_MARKERS:
            if marker in marker_text:
                result.append(f"{relative}: client marker {marker!r}")
        for label, pattern in PATTERNS.items():
            if pattern.search(text):
                result.append(f"{relative}: possible {label}")
    return result


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    issues = findings(root)
    if issues:
        print("SECRET_SCAN=FAIL")
        for issue in issues:
            print(issue)
        return 1
    print("SECRET_SCAN=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
