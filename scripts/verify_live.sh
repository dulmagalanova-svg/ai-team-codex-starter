#!/usr/bin/env bash
set -Eeuo pipefail

systemctl is-active --quiet ai-marketer-agent.service
systemctl is-enabled --quiet ai-marketer-agent.service
python3 /opt/ai-marketer-mini-starter/doctor.py
echo "LIVE_SERVICE_CHECK=PASS"
echo "MANUAL_TELEGRAM_CHECKS_REQUIRED=/start,text,voice,reboot,deny"
