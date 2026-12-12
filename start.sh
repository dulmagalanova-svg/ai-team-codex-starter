#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"
command -v bwrap >/dev/null 2>&1 || {
  echo "ОШИБКА: не установлен bubblewrap" >&2
  exit 1
}
exec python3 -m src.main
