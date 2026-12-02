"""Platform checks for the Codex workspace sandbox."""

from __future__ import annotations

import platform
import shutil
from typing import Callable, Optional


def bubblewrap_ready(
    system_name: Optional[str] = None,
    which: Callable[[str], Optional[str]] = shutil.which,
) -> bool:
    """Return whether the current platform has the required sandbox helper."""

    current_system = system_name or platform.system()
    return current_system != "Linux" or bool(which("bwrap"))
