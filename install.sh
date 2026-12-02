#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"

install_bubblewrap_if_needed() {
  [[ "$(uname -s)" == "Linux" ]] || return 0
  command -v bwrap >/dev/null 2>&1 && return 0

  echo "Устанавливаю bubblewrap для безопасной записи Codex в agent-workspace..."
  command -v apt-get >/dev/null 2>&1 || {
    echo "Не найден apt-get. Установите пакет bubblewrap вручную и повторите ./install.sh"
    exit 1
  }

  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y bubblewrap
  elif command -v sudo >/dev/null 2>&1; then
    sudo apt-get update
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y bubblewrap
  else
    echo "Нужны права администратора. Выполните: sudo apt-get install -y bubblewrap"
    exit 1
  fi

  command -v bwrap >/dev/null 2>&1 || {
    echo "Bubblewrap не появился в PATH после установки. Остановитесь и проверьте установку."
    exit 1
  }
}

command -v python3 >/dev/null || { echo "Нужен Python 3.9 или новее"; exit 1; }
python3 -m src.compat
command -v codex >/dev/null || { echo "Сначала установите Codex CLI по официальной инструкции OpenAI"; exit 1; }
install_bubblewrap_if_needed
python3 -m unittest discover -s tests -v
python3 configure.py
python3 doctor.py
echo "Готово. Запуск: ./start.sh"
