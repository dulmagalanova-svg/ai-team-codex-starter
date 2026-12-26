"""Fixed target integrations. No shell, user-supplied scripts or credentials in chat."""
from __future__ import annotations
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

from . import bundles, inspection
from .site_store import Problem, NAME
from .site_providers import NoRedirect, dns, host
from .photos import save

VERSION='1.0.0'
ORIGIN='dulmagalanova-svg/ai-team-codex-starter'
REPO='https://api.github.com/repos/'
DEPLOY=Path('/srv/coder-pages')
BASE=Path(__file__).resolve().parents[1]


def request(url,token='',payload=None):
    if not url.startswith((REPO,'https://codeload.github.com/'+ORIGIN+'/zip/')):
        raise Problem('Неизвестный адрес GitHub.')
    headers={'User-Agent':'Coder-Studio/1.0','Accept':'application/vnd.github+json'}
    if token:
        headers['Authorization']='Bearer '+token
    body=None if payload is None else json.dumps(payload).encode('utf-8')
    if body is not None:
        headers['Content-Type']='application/json'
    try:
        req=urllib.request.Request(url,headers=headers,data=body)
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=22) as r:
            data=r.read(8*1024**2+1)
            if len(data)>8*1024**2:
                raise ValueError()
            return json.loads(data) if url.startswith(REPO) else data
    except Exception:
        raise Problem('GitHub не подтвердил операцию. Проверь доступ и состояние репозитория.') from None


def release(root):
    if (BASE/'.google-v6-managed').exists() or not (BASE/'update_starter.py').is_file():
        raise Problem('Для управляемого агента нужен отдельный обновлятор.')
    url=REPO+ORIGIN
    sha=request(url+'/commits/main')['sha']
    if not re.fullmatch('[0-9a-f]{40}',sha):
        raise Problem('Некорректный коммит.')
    if sha=='684a835322a0395704364064bcefd31a4efea2e3':
        raise Problem('На GitHub ещё версия 0.4. Текущая установка сохранена.')
    info=request(url+'/contents/VERSION?ref='+sha)
    version=base64.b64decode(info['content']).decode().strip()
    if not re.fullmatch(r'\d{1,4}\.\d{1,4}\.\d{1,4}',version):
        raise Problem('У выпуска нет корректного номера.')
    if tuple(map(int,version.split('.')))<=tuple(map(int,VERSION.split('.'))):
        raise Problem('Новой версии нет. Установлена '+VERSION+'.')
    blob=request('https://codeload.github.com/'+ORIGIN+'/zip/'+sha)
    verify_release(blob,version,sha)
    digest=bundles.sha(blob)
    save(root/('release-'+digest+'.zip'),blob)
    return dict(version=version,commit=sha,digest=digest)


def verify_release(blob,version,sha):
    from update_starter import safe_archive_files
    prefix=ORIGIN.split('/')[-1]+'-'+sha+'/'
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        if len(archive.infolist())>800 or any(not item.filename.startswith(prefix)
                or item.filename[len(prefix):].split('/')[0] in ('.env','.state','.git','agent-workspace')
                for item in archive.infolist()):
            raise Problem('Структура обновления не соответствует стартеру.')
    files=safe_archive_files(blob)
    if (files.get(Path('VERSION'),b'').decode().strip()!=version or
            not all(Path(p) in files for p in ('src/studio.py','src/connections.py','update_starter.py','tests/test_studio.py'))):
        raise Problem('В архиве отсутствуют обязательные файлы Кодера.')


def upgrade(root,plan,base=BASE):
    from update_starter import apply_archive, validate_updated_tree
    blob=(root/('release-'+plan['digest']+'.zip')).read_bytes()
    if bundles.sha(blob)!=plan['digest']:
        raise Problem('Архив изменился. Запроси обновление заново.')
    verify_release(blob,plan['version'],plan['commit'])
    def validate(folder):
        # The existing updater rolls back copied files on any validation failure.
        validate_updated_tree(folder)
        subprocess.run([sys.executable,'-B','-c',
                 'from src.main import Runtime; from src.connections import VERSION; assert VERSION=='+repr(plan['version'])],
                cwd=folder,capture_output=True,timeout=30,check=True)
    with tempfile.TemporaryDirectory() as work:
        from update_starter import safe_archive_files
        directory=Path(work)
        for name,data in safe_archive_files(blob).items():
            path=directory/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
        validate(directory)
    backup=apply_archive(base,blob,validator=validate)
    return backup


def config(root,project):
    file=root/'connections.json'
    if not file.is_file() or file.is_symlink() or file.stat().st_mode & 0o077:
        raise Problem('Настрой подключения в терминале через python3 studio_setup.py. Права файла 0600.')
    cfg=json.loads(file.read_text()).get(project)
    if not isinstance(cfg,dict):
        raise Problem('Нет подключения для этого проекта.')
    return cfg


def repository(cfg):
    name=cfg.get('repo','')
    if (not re.fullmatch(r'[A-Za-z0-9-]+/[\w.-]+',name) or name.split('/')[1] in ('.','..')
        or name.lower()==ORIGIN.lower() or not cfg.get('github')):
        raise Problem('Подключи отдельный репозиторий проекта.')
    return name


def initial(cfg):
    url=REPO+repository(cfg)
    repo=request(url,cfg['github'])
    if repo.get('full_name','').lower()!=cfg['repo'].lower():
        raise Problem('Не совпадает репозиторий.')
    sha=request(url+'/commits/'+repo['default_branch'],cfg['github'])['sha']
    if not re.fullmatch('[a-f0-9]{40}',sha):
        raise Problem('Проверь исходный коммит.')
    return sha


def branch(cfg,project,files,base):
    url=REPO+repository(cfg)
    def post(path,body):
        return request(url+'/git/'+path,cfg['github'],body)
    if initial(cfg)!=base:
        raise Problem('Ветка изменилась. Запроси публикацию повторно.')
    entries=[]
    if len(files)>60:
        raise Problem('Для GitHub через бота нужно до 60 файлов.')
    for path,b in sorted(files.items()):
        blob=post('blobs',dict(content=base64.b64encode(b).decode(),encoding='base64'))
        if blob.get('sha')!=hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest():
            raise Problem('GitHub вернул другую версию файла.')
        entries.append(dict(path='public/'+path,mode='100644',type='blob',sha=blob['sha']))
    tree=post('trees',dict(base_tree=base,tree=entries))
    commit=post('commits',dict(message='Добавить макет '+project,tree=tree['sha'],parents=[base]))
    ref='coder-'+project+'-'+secrets.token_hex(4)
    post('refs',dict(ref='refs/heads/'+ref,sha=commit['sha']))
    result=request(url+'/git/ref/heads/'+ref,cfg['github'])
    if result['object']['sha']!=commit['sha']:
        raise Problem('Проверь ветку на GitHub.')
    return 'Создана отдельная ветка https://github.com/'+cfg['repo']+'/tree/'+ref+'/public'


def location(project):
    if not re.fullmatch(NAME,project):
        raise Problem('Недопустимый проект.')
    folder=DEPLOY/project
    if DEPLOY.is_symlink() or folder.is_symlink() or not folder.is_dir():
        raise Problem('Не подготовлен отдельный корень статического сайта.')
    return folder


def current(folder):
    link=folder/'current'
    if link.is_symlink():
        name=os.readlink(link)
        if not re.fullmatch('v-[a-f0-9]{16}',name) or (folder/name).is_symlink() or not (folder/name).is_dir():
            raise Problem('Проверь предыдущую версию сайта.')
        return name
    if link.exists():
        raise Problem('Путь занят. Никаких замен.')
    return ''


def swap(folder,name):
    tmp=folder/('.switch-'+secrets.token_hex(10))
    tmp.symlink_to(name,target_is_directory=True)
    os.replace(tmp,folder/'current')


def deploy(project,files,cfg,expected):
    domain=host(cfg['domain'])
    folder=location(project)
    if current(folder)!=expected:
        raise Problem('Активная версия уже изменилась.')
    if inspection.audit(files):
        raise Problem('Исправь замечания /check до публикации.')
    name='v-'+secrets.token_hex(8)
    stage=folder/name
    bundles.write_new(stage,files)
    if bundles.collect(stage,True)!=files:
        raise Problem('Предварительная копия отличается.')
    for p in stage.rglob('*'):
        p.chmod(0o755 if p.is_dir() else 0o644)
    stage.chmod(0o755)
    url='https://'+domain+'/'
    swap(folder,name)
    try:
        if inspection.fetch(url,0)!=files['index.html']:
            raise ValueError()
    except Exception:
        if current(folder)!=name:
            raise Problem('Проверь состояние сайта. Версия изменилась во время проверки.')
        if expected:
            swap(folder,expected)
        else:
            os.replace(folder/'current',folder/('.unverified-'+name))
        raise Problem('HTTPS не подтвердил index.html. Переключение отменено.')
    return 'Проверен ответ HTTPS и содержимое index.html · '+url
