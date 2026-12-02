#!/usr/bin/env python3
"""Rewrite only host-specific starter paths after copying to another machine."""

from __future__ import annotations

import os
import stat
from pathlib import Path


PATH_KEYS = {
    "AGENT_WORKSPACE": lambda root: root / "agent-workspace",
    "AGENT_STATE_DIR": lambda root: root / ".state",
    "AGENT_ATTACHMENTS_DIR": lambda root: root / ".state" / "attachments",
}


def make_workspace_writable(workspace: Path) -> None:
    """Repair ownership and owner-write bits preserved by a cross-machine rsync."""

    workspace = Path(workspace)
    current_uid = os.getuid() if hasattr(os, "getuid") else None
    current_gid = os.getgid() if hasattr(os, "getgid") else None
    for path in (workspace, *workspace.rglob("*")):
        if path.is_symlink():
            continue
        if current_uid is not None and current_gid is not None:
            os.chown(path, current_uid, current_gid)
        mode = stat.S_IMODE(path.stat().st_mode)
        required = stat.S_IRUSR | stat.S_IWUSR
        if path.is_dir():
            required |= stat.S_IXUSR
        path.chmod(mode | required)


def relocate(root: Path) -> None:
    root = Path(root).resolve()
    env = root / ".env"
    if not env.is_file():
        raise FileNotFoundError(".env not found; configure the local agent first")

    original = env.read_text(encoding="utf-8").splitlines()
    seen = set()
    updated = []
    for line in original:
        key = line.split("=", 1)[0] if "=" in line else ""
        if key in PATH_KEYS:
            updated.append(f"{key}={PATH_KEYS[key](root)}")
            seen.add(key)
        else:
            updated.append(line)
    for key, factory in PATH_KEYS.items():
        if key not in seen:
            updated.append(f"{key}={factory(root)}")

    workspace = root / "agent-workspace"
    workspace.mkdir(exist_ok=True)
    make_workspace_writable(workspace)
    (root / ".state" / "attachments").mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = root / ".env.relocate.tmp"
    temporary.write_text("\n".join(updated).rstrip() + "\n", encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, env)
    print("Server paths updated. Secret values were not displayed.")


def main() -> None:
    relocate(Path(__file__).resolve().parent)


if __name__ == "__main__":
    main()
