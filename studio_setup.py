"""One-time owner setup on a dedicated Ubuntu host. No chat secrets."""
from __future__ import annotations
import argparse
import getpass
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from src.config import load_config, load_env_file
from src.site_providers import host
from src.studio import project_name, dump
from src.site_store import Problem
from src.connections import repository,DEPLOY
from src.photos import read


def caddy(project,domain):
    return (host(domain)+' {\n    root * /srv/coder-pages/'+project_name(project)+'/current\n'
        '    header X-Content-Type-Options nosniff\n    header Referrer-Policy no-referrer\n'
        '    header X-Frame-Options DENY\n    file_server\n}\n')


def setup():
    parser=argparse.ArgumentParser(description='Отдельный домен и репозиторий для проекта')
    parser.add_argument('project')
    parser.add_argument('--domain')
    parser.add_argument('--github',metavar='OWNER/REPO')
    parser.add_argument('--cloudflare',action='store_true')
    parser.add_argument('--prepare-host',action='store_true')
    args=parser.parse_args()
    name=project_name(args.project)
    if name=='home':
        raise Problem('Укажи название проекта.')
    load_env_file(Path('.env'))
    user=load_config()
    folder=user.state_dir/('studio-'+str(user.owner_id))
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    file=folder/'connections.json'
    data=read(file)
    group=data.setdefault(name,{})
    if args.domain:
        domain=host(args.domain)
        if any(c.get('domain')==domain and k!=name for k,c in data.items()):
            raise Problem('Этот домен занят другим проектом.')
        if domain!=group.get('domain'):
            for key in ('zone','ip','token'):
                group.pop(key,None)
        group['domain']=domain
    if args.github:
        group['repo']=args.github
        group['github']=getpass.getpass('Токен целевого репозитория GitHub: ').strip()
        repository(group)
    if args.cloudflare:
        host(group.get('domain',''))
        ip=ipaddress.IPv4Address(input('Публичный IPv4 сервера: ').strip())
        zone=input('Zone ID: ').strip()
        token=getpass.getpass('Токен DNS выбранной зоны Cloudflare: ').strip()
        if not ip.is_global or ip.is_multicast or not re.fullmatch('[a-f0-9]{32}',zone) or not token:
            raise Problem('Проверь параметры зоны.')
        group.update(ip=str(ip),zone=zone,token=token)
    if args.prepare_host:
        if os.geteuid()!=0 or not shutil.which('caddy'):
            raise Problem('Нужны root и установленный Caddy.')
        cfg=caddy(name,group.get('domain',''))
        print(cfg)
        subprocess.run(['caddy','adapt','--config','-','--adapter','caddyfile'],
                       input=cfg,text=True,stdout=subprocess.DEVNULL,check=True)
        if DEPLOY.is_symlink() or (DEPLOY/name).is_symlink():
            raise Problem('Нужна выделенная папка.')
        (DEPLOY/name).mkdir(mode=0o755,parents=True,exist_ok=True)
        if not (folder/(name+'.Caddyfile')).exists():
            (folder/(name+'.Caddyfile')).write_text(cfg)
        else:
            if (folder/(name+'.Caddyfile')).read_text()!=cfg:
                raise Problem('Предыдущая конфигурация отличается. Проверь вручную до включения.')
        print('Конфигурация проверена. Службы и DNS не изменены.')
    if group:
        dump(file,data)
        print('Настройки сохранены локально с правами 0600.')


if __name__=='__main__':
    try:
        setup()
    except (Problem,ValueError,OSError,subprocess.SubprocessError) as error:
        raise SystemExit(str(error) if isinstance(error,Problem) else 'Не удалось настроить подключение. Проверь параметры.')
