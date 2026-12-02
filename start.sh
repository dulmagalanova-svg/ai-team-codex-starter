#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" == "Linux" ]] && ! command -v bwrap >/dev/null 2>&1; then
  echo "ОШИБКА: не установлен bubblewrap, поэтому Codex не сможет менять AGENTS.md."
  echo "Выполните: apt-get update && apt-get install -y bubblewrap"
  exit 1
fi
exec python3 -m src.main
