#!/usr/bin/env bash
set -Eeuo pipefail

SOURCE_ROOT=$(cd "$(dirname "$0")" && pwd)
APP_DIR=/opt/ai-marketer-mini-starter
DATA_DIR=/var/lib/ai-marketer-agent
CONFIG_DIR=/etc/ai-marketer-agent
SERVICE_USER=ai-marketer
SERVICE_HOME=/home/ai-marketer
CODEX_BIN=$SERVICE_HOME/.local/bin/codex

die() {
  echo "ОШИБКА: $*" >&2
  exit 1
}

[[ ${EUID:-$(id -u)} -eq 0 ]] || die "запустите: sudo bash install.sh"
if [[ -e "$APP_DIR/src" || -e "$CONFIG_DIR/agent.env" ]]; then
  die "обнаружена существующая установка; install.sh предназначен для чистой Ubuntu"
fi
[[ -r /etc/os-release ]] || die "не удалось определить систему"
. /etc/os-release
[[ ${ID:-} == ubuntu ]] || die "поддерживается только Ubuntu LTS"
case "${VERSION_ID:-}" in
  22.04|24.04|26.04) ;;
  *) die "нужна поддерживаемая Ubuntu LTS (22.04, 24.04 или 26.04)" ;;
esac

echo "Шаг 1/7. Устанавливаю системные пакеты"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  bubblewrap ca-certificates curl fonts-dejavu-core git python3 python3-pil

echo "Шаг 2/7. Создаю отдельного пользователя без sudo"
if ! id "$SERVICE_USER" >/dev/null 2>&1; then
  adduser --disabled-password --gecos "" "$SERVICE_USER"
fi
install -d -o root -g root -m 0755 "$APP_DIR"
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0700 \
  "$DATA_DIR" "$DATA_DIR/users" "$DATA_DIR/system"
install -d -o root -g "$SERVICE_USER" -m 0750 "$CONFIG_DIR"

echo "Шаг 3/7. Копирую только код стартера"
for path in src tests templates docs scripts systemd; do
  cp -a "$SOURCE_ROOT/$path" "$APP_DIR/$path"
done
for file in README.md LICENSE VERSION .env.example install.sh start.sh doctor.py \
  server_configure.py service_install.py update.sh uninstall.sh; do
  install -o root -g root -m 0644 "$SOURCE_ROOT/$file" "$APP_DIR/$file"
done
chown -R root:root "$APP_DIR"
find "$APP_DIR" -type d -exec chmod 0755 {} +
find "$APP_DIR" -type f -exec chmod 0644 {} +
chmod 0755 "$APP_DIR/start.sh" "$APP_DIR/doctor.py" \
  "$APP_DIR/server_configure.py" "$APP_DIR/service_install.py" \
  "$APP_DIR/update.sh" "$APP_DIR/uninstall.sh"
chmod 0755 "$APP_DIR/scripts/scan_secrets.py" "$APP_DIR/scripts/smoke_test.py" \
  "$APP_DIR/scripts/verify_live.sh"

echo "Шаг 4/7. Проверяю код до подключения аккаунтов"
cd "$APP_DIR"
python3 -m compileall -q src tests server_configure.py service_install.py doctor.py
python3 -m unittest discover -s tests -q
python3 scripts/scan_secrets.py .

echo "Шаг 5/7. Устанавливаю официальный Codex CLI для сервисного пользователя"
if [[ ! -x "$CODEX_BIN" ]]; then
  runuser -u "$SERVICE_USER" -- env HOME="$SERVICE_HOME" sh -c \
    'cd /tmp && curl -fsSL https://chatgpt.com/codex/install.sh | CODEX_NON_INTERACTIVE=1 sh'
fi
"$CODEX_BIN" --version
if ! runuser -u "$SERVICE_USER" -- env HOME="$SERVICE_HOME" \
  "$CODEX_BIN" login status >/dev/null 2>&1; then
  echo "Сейчас откроется безопасный вход Codex по коду устройства."
  runuser -u "$SERVICE_USER" -- env HOME="$SERVICE_HOME" \
    "$CODEX_BIN" login --device-auth
fi
runuser -u "$SERVICE_USER" -- env HOME="$SERVICE_HOME" \
  "$CODEX_BIN" login status >/dev/null

echo "Шаг 6/7. Запрашиваю Telegram и Groq секреты скрытым вводом"
if [[ ! -f "$CONFIG_DIR/agent.env" ]]; then
  python3 "$APP_DIR/server_configure.py"
else
  echo "Существующий agent.env сохранён без изменений."
fi

echo "Шаг 7/7. Включаю автозапуск 24/7 и запускаю диагностику"
python3 "$APP_DIR/service_install.py"
python3 "$APP_DIR/doctor.py"
echo "ГОТОВО. Напишите боту /start, затем /post Ваша тема."
