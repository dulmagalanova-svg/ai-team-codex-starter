#!/usr/bin/env python3
"""One-time host enrollment on a dedicated Ubuntu server. Dry run by default."""
import argparse
import getpass
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile

from src.config import load_config, load_env_file
from src.site_providers import host, Kassa
from src.site_store import db, Problem
from src.site_web import CONFIG,ROOT
from src.site_ops import UNITS

CODE=Path('/opt/coder-sites')
SYSTEM=Path('/etc/systemd/system')


def render(domain):
    domain=host(domain)
    caddy="""{
    admin off
    persist_config off
}
"""+domain+""" {
    request_body {
        max_size 16KB
    }
    reverse_proxy 127.0.0.1:18419
}
"""
    common="""[Unit]
After=network-online.target
Wants=network-online.target
[Service]
Restart=on-failure
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
"""
    end="""
[Install]
WantedBy=multi-user.target
"""
    app=common+"""User=coderweb
Group=coderweb
WorkingDirectory=/opt/coder-sites
ReadWritePaths=/var/lib/coder-sites
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/usr/bin/gunicorn --workers 2 --timeout 40 --bind 127.0.0.1:18419 'src.site_web:create_app()'
"""+end
    tls=common+"""DynamicUser=true
StateDirectory=coder-sites-tls
Environment=HOME=/var/lib/coder-sites-tls
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
ExecStart=/opt/coder-sites/caddy run --config /opt/coder-sites/Caddyfile --adapter caddyfile
"""+end
    return caddy,app,tls


def check_ports():
    for port in (80,443,18419):
        with socket.socket() as sock:
            sock.bind(('0.0.0.0',port))


def write_new(path,content,mode,group=None):
    with path.open('x',encoding='utf-8') as f:
        os.fchmod(f.fileno(),mode)
        if group is not None:
            os.fchown(f.fileno(),0,group)
        f.write(content)


def call(*args,**kwargs):
    subprocess.run(args,check=True,**kwargs)


def packages():
    if not Path('/usr/bin/gunicorn').exists() or not shutil.which('caddy'):
        call('apt-get','update')
    if not Path('/usr/bin/gunicorn').exists():
        call('apt-get','install','-y','gunicorn')
    if shutil.which('caddy'):
        shutil.copyfile(shutil.which('caddy'),CODE/'caddy')
    else:
        # Extract just the distro binary so no default Caddy service takes over port 80.
        with tempfile.TemporaryDirectory() as d:
            call('apt-get','download','caddy',cwd=d)
            package,=Path(d).glob('caddy*.deb')
            call('dpkg-deb','-x',str(package),d+'/pkg')
            shutil.copyfile(Path(d)/'pkg/usr/bin/caddy',CODE/'caddy')
    (CODE/'caddy').chmod(0o755)


def install(domain):
    import pwd
    source=Path(__file__).resolve().parent
    if os.geteuid()!=0 or not Path('/run/systemd/system').exists() or not (source/'.env').is_file():
        raise Problem('Запусти из настроенной установки кодера на Ubuntu с systemd от root.')
    load_env_file(source/'.env')
    config=load_config()
    if config.state_dir!=(source/'.state').resolve() or config.workspace!=(source/'agent-workspace').resolve():
        raise Problem('Нужны штатные пути папки кодера.')
    for dest in [CONFIG,ROOT,CODE,*(SYSTEM/u for u in UNITS)]:
        if dest.exists() or dest.is_symlink():
            raise Problem('Установка уже существует или путь занят. Существующие файлы не заменены.')
    try:
        pwd.getpwnam('coderweb')
    except KeyError:
        pass
    else:
        raise Problem('Имя системного пользователя уже занято.')
    check_ports()
    web={'domain':domain}
    settings=dict(owner=config.owner_id,state=str(config.state_dir),domain=domain)
    if input('Настроить новую A-запись через Cloudflare? [да/нет] ').strip()=='да':
        ip=ipaddress.IPv4Address(input('Публичный IPv4 этого сервера: ').strip())
        zone=input('Zone ID: ').strip()
        if not ip.is_global or not re.fullmatch('[a-f0-9]{32}',zone):
            raise Problem('Проверь IP и зону.')
        settings.update(ip=str(ip),zone=zone,token=getpass.getpass('Токен DNS одной зоны: ').strip())
    if input('Подключить тестовый магазин ЮKassa? [да/нет] ').strip()=='да':
        web.update(shop=input('Идентификатор тестового магазина: ').strip(),
                   key=getpass.getpass('Тестовый ключ: ').strip())
        Kassa(web)
    if input('Установить пакеты и создать службы для '+domain+'? Введи ДА: ')!='ДА':
        return
    os.umask(0o022)
    CODE.mkdir()
    packages()
    caddy,app,tls=render(domain)
    write_new(CODE/'Caddyfile',caddy,0o644)
    call(str(CODE/'caddy'),'adapt','--config',str(CODE/'Caddyfile'),'--adapter','caddyfile',stdout=subprocess.DEVNULL)
    call('useradd','--system','--user-group','--no-create-home','--shell','/usr/sbin/nologin','coderweb')
    user=pwd.getpwnam('coderweb')
    (CODE/'src').mkdir()
    for module in ('__init__','site_providers','site_store','site_web'):
        shutil.copyfile(source/'src'/(module+'.py'),CODE/'src'/(module+'.py'))
    CONFIG.mkdir(mode=0o750)
    os.chown(CONFIG,0,user.pw_gid)
    write_new(CONFIG/'web.json',json.dumps(web),0o640,user.pw_gid)
    write_new(CONFIG/'host.json',json.dumps(settings),0o600)
    ROOT.mkdir(mode=0o700)
    path=ROOT/'sites.db'
    with db(path):
        pass
    path.chmod(0o600)
    os.chown(path,user.pw_uid,user.pw_gid)
    os.chown(ROOT,user.pw_uid,user.pw_gid)
    for unit,content in zip(UNITS,(app,tls)):
        write_new(SYSTEM/unit,content,0o644)
    call('systemctl','daemon-reload')
    print('Настройка сохранена. Службы пока не запущены. В Telegram отправь /site status.')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--install',action='store_true')
    args=parser.parse_args()
    if not args.install:
        render('learn.example.org')
        print('План для отдельного Ubuntu 24.04. Нужны свободные порты 80, 443, 18419. Изменений нет.')
        return
    if not sys.stdin.isatty() or sys.platform!='linux':
        raise SystemExit('Нужен интерактивный терминал Ubuntu.')
    try:
        install(host(input('Учебный домен без https:// и пути: ').strip().lower()))
    except Problem as ex:
        raise SystemExit(str(ex))
    except (OSError,ValueError,subprocess.SubprocessError):
        raise SystemExit('Настройка прервана. Проверь порты, пакеты и созданные файлы. Службы не запускай до проверки.')


if __name__=='__main__':
    main()
