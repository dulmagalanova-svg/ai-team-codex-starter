"""Runtime compatibility checks used by the installer."""

from __future__ import annotations

import sys
from typing import Sequence


MINIMUM_PYTHON = (3, 9)


def is_supported_python(version: Sequence[int]) -> bool:
    return tuple(version[:2]) >= MINIMUM_PYTHON


def main() -> int:
    if is_supported_python(sys.version_info):
        return 0
    print("Нужен Python 3.9 или новее", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
