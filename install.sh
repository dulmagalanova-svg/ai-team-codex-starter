#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Нужен Python 3.9 или новее"; exit 1; }
python3 -m src.compat
command -v codex >/dev/null || { echo "Сначала установите Codex CLI по официальной инструкции OpenAI"; exit 1; }
python3 -m unittest discover -s tests -v
python3 configure.py
python3 doctor.py
echo "Готово. Запуск: ./start.sh"
