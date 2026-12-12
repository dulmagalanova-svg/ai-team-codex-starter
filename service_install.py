#!/usr/bin/env python3
"""Install the starter as a hardened systemd service."""

from __future__ import annotations

import os
import platform
import pwd
import shutil
import subprocess
from pathlib import Path


SERVICE_NAME = "ai-marketer-agent.service"
SERVICE_USER = "ai-marketer"
ENV_PATH = Path("/etc/ai-marketer-agent/agent.env")
DEFAULT_UNIT_PATH = Path("/etc/systemd/system") / SERVICE_NAME


def render_unit(
    root: Path = Path("/opt/ai-marketer-mini-starter"),
    home: Path = Path("/home/ai-marketer"),
    service_user: str = SERVICE_USER,
) -> str:
    root = Path(root).resolve()
    home = Path(home).resolve()
    return f"""[Unit]
Description=Telegram AI Marketer Agent on Codex
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User={service_user}
Group={service_user}
WorkingDirectory={root}
EnvironmentFile={ENV_PATH}
Environment=HOME={home}
Environment=PATH={home}/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
Environment=PYTHONUNBUFFERED=1
ExecStart={root / 'start.sh'}
Restart=on-failure
RestartSec=5
KillMode=control-group
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=/var/lib/ai-marketer-agent {home}/.codex
CapabilityBoundingSet=
RestrictSUIDSGID=true
StandardOutput=journal
StandardError=journal
SyslogIdentifier=ai-marketer-agent

[Install]
WantedBy=multi-user.target
"""


def write_unit(
    root: Path = Path("/opt/ai-marketer-mini-starter"),
    unit_path: Path = DEFAULT_UNIT_PATH,
    home: Path = Path("/home/ai-marketer"),
) -> str:
    root = Path(root).resolve()
    if not (root / "start.sh").is_file():
        raise FileNotFoundError(f"start.sh not found in {root}")
    content = render_unit(root=root, home=home)
    temporary = Path(unit_path).with_name(f".{Path(unit_path).name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.chmod(0o644)
    os.replace(temporary, unit_path)
    return content


def main() -> int:
    if platform.system() != "Linux" or not shutil.which("systemctl"):
        print("ОШИБКА: служба 24/7 устанавливается только на Ubuntu с systemd.")
        return 1
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        print("ОШИБКА: запустите от root через install.sh")
        return 1
    try:
        pwd.getpwnam(SERVICE_USER)
    except KeyError:
        print(f"ОШИБКА: пользователь {SERVICE_USER} не создан.")
        return 1
    if not ENV_PATH.is_file():
        print(f"ОШИБКА: сначала создайте {ENV_PATH} через server_configure.py")
        return 1
    write_unit()
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", "--now", SERVICE_NAME], check=True)
    active = subprocess.run(
        ["systemctl", "is-active", "--quiet", SERVICE_NAME], check=False
    ).returncode == 0
    if not active:
        print(f"ОШИБКА: journalctl -u {SERVICE_NAME} -n 100 --no-pager")
        return 1
    print(f"ГОТОВО: {SERVICE_NAME} active и enabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
