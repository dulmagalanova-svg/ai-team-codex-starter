#!/usr/bin/env bash
set -Eeuo pipefail

SERVICE=ai-marketer-agent.service

[[ ${EUID:-$(id -u)} -eq 0 ]] || {
  echo "ОШИБКА: запустите от root" >&2
  exit 1
}

systemctl disable --now "$SERVICE" 2>/dev/null || true
rm -f "/etc/systemd/system/$SERVICE"
systemctl daemon-reload
rm -rf /opt/ai-marketer-mini-starter

if [[ ${1:-} == --purge-data ]]; then
  read -r -p "Введите PURGE, чтобы удалить конфигурацию и данные агента: " answer
  [[ $answer == PURGE ]] || {
    echo "Данные сохранены."
    exit 1
  }
  rm -rf /var/lib/ai-marketer-agent /etc/ai-marketer-agent
  userdel -r ai-marketer 2>/dev/null || true
  echo "Код, конфигурация и локальные данные удалены."
else
  echo "Код и служба удалены. Данные и секреты сохранены для восстановления."
  echo "Для полного удаления: sudo bash uninstall.sh --purge-data"
fi
