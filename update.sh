#!/usr/bin/env bash
set -Eeuo pipefail

SOURCE_ROOT=$(cd "$(dirname "$0")" && pwd)
APP_DIR=/opt/ai-marketer-mini-starter
CONFIG_FILE=/etc/ai-marketer-agent/agent.env
SERVICE=ai-marketer-agent.service

die() {
  echo "ОШИБКА: $*" >&2
  exit 1
}

[[ ${EUID:-$(id -u)} -eq 0 ]] || die "запустите: sudo bash update.sh"
[[ -d "$APP_DIR/src" ]] || die "действующая установка не найдена"
[[ -f "$CONFIG_FILE" ]] || die "защищённая конфигурация не найдена"

echo "Проверяю пакеты для PNG-каруселей"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y fonts-dejavu-core python3-pil

stamp=$(date -u +%Y%m%dT%H%M%SZ)
stage_root=$(mktemp -d /opt/ai-marketer-update.XXXXXX)
stage_app="$stage_root/app"
backup="$APP_DIR.previous-$stamp"
mkdir -p "$stage_app"

echo "Шаг 1/4. Собираю и проверяю новую версию отдельно"
for path in src tests templates docs scripts systemd .github; do
  cp -a "$SOURCE_ROOT/$path" "$stage_app/$path"
done
for file in README.md LICENSE VERSION .env.example install.sh start.sh doctor.py \
  server_configure.py service_install.py update.sh uninstall.sh; do
  install -o root -g root -m 0644 "$SOURCE_ROOT/$file" "$stage_app/$file"
done
find "$stage_app" -type d -exec chmod 0755 {} +
find "$stage_app" -type f -exec chmod 0644 {} +
chmod 0755 "$stage_app/install.sh" "$stage_app/start.sh" "$stage_app/doctor.py" \
  "$stage_app/server_configure.py" "$stage_app/service_install.py" \
  "$stage_app/update.sh" "$stage_app/uninstall.sh"
chmod 0755 "$stage_app/scripts/scan_secrets.py" \
  "$stage_app/scripts/smoke_test.py" "$stage_app/scripts/verify_live.sh"

cd "$stage_app"
python3 -m compileall -q src tests server_configure.py service_install.py doctor.py
python3 -m unittest discover -s tests -q
python3 scripts/scan_secrets.py .

echo "Шаг 2/4. Останавливаю службу и сохраняю предыдущую версию"
systemctl stop "$SERVICE"
mv "$APP_DIR" "$backup"

echo "Шаг 3/4. Включаю проверенную версию"
mv "$stage_app" "$APP_DIR"
rmdir "$stage_root"

if systemctl start "$SERVICE" && systemctl is-active --quiet "$SERVICE"; then
  echo "Шаг 4/4. Проверяю службу"
  python3 "$APP_DIR/doctor.py"
  echo "ГОТОВО. Обновление установлено. Резервная копия: $backup"
  exit 0
fi

echo "Новая версия не запустилась. Возвращаю предыдущую." >&2
mv "$APP_DIR" "$APP_DIR.failed-$stamp"
mv "$backup" "$APP_DIR"
systemctl start "$SERVICE"
systemctl is-active --quiet "$SERVICE" || die "откат выполнен, но служба не запустилась"
die "обновление отменено; предыдущая версия восстановлена"
