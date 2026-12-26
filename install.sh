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
if [[ "$(uname -s)" == "Linux" ]] && command -v apt-get >/dev/null; then
  if ! python3 -c 'from src.photos import support; assert support()' 2>/dev/null || ! command -v heif-convert >/dev/null; then
    echo "Для приёма снимков установим Pillow и конвертер HEIC."
    prefix=()
    if [[ "$(id -u)" != 0 ]]; then prefix=(sudo); fi
    "${prefix[@]}" apt-get update
    "${prefix[@]}" apt-get install -y python3-pil libheif-examples
  fi
fi
if [[ "$(uname -s)" == "Linux" ]] && command -v apt-get >/dev/null; then
  if ! command -v ffmpeg >/dev/null || ! command -v pdftotext >/dev/null || ! command -v antiword >/dev/null || ! command -v xls2csv >/dev/null; then
    echo "Подготовка обработки видео, аудио, PDF и офисных документов."
    if [[ "$(id -u)" == 0 ]]; then
      apt-get update && apt-get install -y ffmpeg poppler-utils antiword catdoc
    else
      sudo apt-get update && sudo apt-get install -y ffmpeg poppler-utils antiword catdoc
    fi
  fi
fi
python3 -c 'from src.photos import support; import sys; sys.exit(0 if support() else "Для фото нужен Pillow с JPEG, PNG и WebP. Установите его для текущего python3.")'
python3 -m unittest discover -s tests -v
python3 configure.py
python3 doctor.py
echo "Готово. Запуск: ./start.sh"
