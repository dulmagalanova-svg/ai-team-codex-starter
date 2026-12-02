#!/usr/bin/env python3
"""Install the starter as one persistent systemd service on Linux."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path


SERVICE_NAME = "ai-agent.service"
DEFAULT_UNIT_PATH = Path("/etc/systemd/system") / SERVICE_NAME


def render_unit(root: Path, home: Path) -> str:
    root = Path(root).resolve()
    home = Path(home).resolve()
    return f"""[Unit]
Description=Personal Telegram AI Agent on Codex
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory={root}
Environment=HOME={home}
Environment=PATH={home}/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
Environment=PYTHONUNBUFFERED=1
ExecStart={root / 'start.sh'}
Restart=on-failure
RestartSec=5
KillMode=control-group

[Install]
WantedBy=multi-user.target
"""


def write_unit(root: Path, unit_path: Path = DEFAULT_UNIT_PATH, home: Path = Path("/root")) -> str:
    root = Path(root).resolve()
    start = root / "start.sh"
    if not start.is_file():
        raise FileNotFoundError(f"start.sh not found in {root}")
    start.chmod(start.stat().st_mode | 0o100)
    content = render_unit(root=root, home=home)
    unit_path = Path(unit_path)
    temporary = unit_path.with_name(f".{unit_path.name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.chmod(0o644)
    os.replace(temporary, unit_path)
    return content


def main() -> int:
    if platform.system() != "Linux" or not shutil.which("systemctl"):
        print("ОШИБКА: служба 24/7 устанавливается только на Linux с systemd.")
        return 1
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        print("ОШИБКА: запустите командой sudo python3 service_install.py")
        return 1

    root = Path(__file__).resolve().parent
    home = Path(os.environ.get("HOME", "/root"))
    write_unit(root=root, home=home)
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", SERVICE_NAME], check=True)
    subprocess.run(["systemctl", "restart", SERVICE_NAME], check=True)
    active = subprocess.run(
        ["systemctl", "is-active", "--quiet", SERVICE_NAME], check=False
    ).returncode == 0
    if not active:
        print("ОШИБКА: служба создана, но не запустилась. Выполните:")
        print(f"journalctl -u {SERVICE_NAME} -n 100 --no-pager")
        return 1
    print("ГОТОВО: ai-agent.service активна и будет запускаться после перезагрузки.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
