"""Bounded project ZIPs. Never execute archive members or restore over live files."""
from __future__ import annotations
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import stat
import zipfile

from .site_store import Problem
from .photos import save

STATIC = set('html htm css js mjs json png jpg jpeg webp gif ico avif woff woff2 ttf mp3 mp4 webm ogg wav txt xml webmanifest'.split())
SOURCE = STATIC | set('py md sql toml csv ts jsx tsx yml yaml'.split())
LIMIT = 20 * 1024**2
BLOCK = re.compile(
    rb'-----BEGIN [^\n]{0,40}'
    rb'PRIVATE KEY-----|github_pat_[\w-]{25,}|gh[pousr]_\w{24,}|[0-9]{7,}:[a-zA-Z0-9_-]{30,}|'
    rb'sk-[a-zA-Z0-9_-]{30,}|(?i:\b(?:api_key|secret|password|token)\b\s*[:=]\s*["\x27][^"\x27\r\n]{8,}["\x27])')


def path_ok(name):
    parts = name.split('/')
    if (len(parts)>12 or len(name)>240 or any(
            not re.fullmatch(r'[\w-][\w .@()-]{0,109}',s) or s.endswith((' ','.'))
            or s.casefold() in ('agents.md','node_modules','__pycache__','credentials.json',
                                'auth.json','secrets.json','config.local.json','desktop.ini')
            for s in parts)):
        raise Problem('Есть недопустимое имя файла, служебная папка или выход из проекта.')


def validate(files, static=False):
    if not files or len(files)>350 or sum(map(len,files.values()))>LIMIT:
        raise Problem('Нужны от 1 до 350 файлов общим объёмом до 20 МБ.')
    if len({n.casefold() for n in files})!=len(files):
        raise Problem('Повторяющиеся имена в архиве.')
    for name,data in files.items():
        path_ok(name)
        ext=PurePosixPath(name).suffix.lower()[1:]
        if ext not in (STATIC if static else SOURCE):
            raise Problem('Тип файла не поддерживается в этой папке проекта.')
        if BLOCK.search(data):
            raise Problem('Обнаружен возможный секрет. Убери ключи из проекта.')
        if ext in ('html','htm','css','js','mjs','json','py','md','txt'):
            try:
                data.decode('utf-8')
            except UnicodeError:
                raise Problem('Сохрани текстовые файлы в UTF-8.')
    return files


def collect(folder, static=False):
    folder=Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise Problem('Нет обычной папки проекта.')
    files={}
    remaining=LIMIT
    for p in folder.rglob('*'):
        name=p.relative_to(folder).as_posix()
        path_ok(name)
        if p.is_symlink():
            raise Problem('В проекте есть ссылка. Нужны обычные файлы.')
        if p.is_dir():
            continue
        if not p.is_file() or p.stat().st_nlink!=1 or p.stat().st_size>remaining or len(files)>=350:
            raise Problem('Недопустимый файл или превышен лимит проекта.')
        with p.open('rb') as f:
            data=f.read(remaining+1)
        remaining-=len(data)
        files[name]=data
    return validate(files,static)


def pack(files):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as archive:
        for name,data in sorted(validate(files).items()):
            info=zipfile.ZipInfo(name,(2026,1,1,0,0,0))
            archive.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED)
    if out.tell()>LIMIT:
        raise Problem('Архив не помещается в лимит 20 МБ.')
    return out.getvalue()


def unpack(data):
    files={}
    if len(data)>LIMIT:
        raise Problem('Слишком большой архив.')
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members=archive.infolist()
            if len(members)>500 or sum(m.file_size for m in members)>LIMIT:
                raise Problem('Архив слишком большой после распаковки.')
            for m in members:
                name=m.filename.rstrip('/')
                path_ok(name)
                mode=stat.S_IFMT(m.external_attr>>16)
                if (m.flag_bits&1 or mode not in (0,stat.S_IFREG,stat.S_IFDIR)
                        or m.filename!=m.orig_filename or name in files):
                    raise Problem('Нельзя распаковать шифрованные, специальные или повторные файлы.')
                if not m.is_dir():
                    files[name]=archive.read(m)
    except (OSError,ValueError,RuntimeError,zipfile.BadZipFile,NotImplementedError):
        raise Problem('Не читается ZIP. Проверь архив.')
    return validate(files)


def write_new(folder,files):
    validate(files)
    folder.mkdir(mode=0o700,parents=True,exist_ok=False)
    for name,data in files.items():
        target=folder/name
        target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with target.open('xb') as f:
            f.write(data)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Versions:
    def __init__(self,space,state):
        self.space=space
        self.work=space/'work'
        self.folder=state/'versions'
        self.folder.mkdir(parents=True,mode=0o700,exist_ok=True)

    def history(self):
        return sorted(p for p in self.folder.glob('*.zip') if re.fullmatch(r'\d{6}-[a-f0-9]{64}\.zip',p.name))

    def content(self):
        if self.work.is_symlink():
            raise Problem('Недопустимая папка work.')
        if not self.work.exists() or not any(self.work.iterdir()):
            return b''
        return pack(collect(self.work))

    def snapshot(self):
        blob=self.content()
        if not blob:
            return None
        versions=self.history()
        if versions and versions[-1].stem.endswith(sha(blob)):
            return versions[-1]
        name=f'{len(versions)+1:06d}-'+sha(blob)+'.zip'
        save(self.folder/name,blob)
        return self.folder/name

    def version(self,number):
        if not re.fullmatch(r'[1-9]\d{0,5}',number) or int(number)>len(self.history()):
            raise Problem('Проверь номер в /versions.')
        path=self.history()[int(number)-1]
        blob=path.read_bytes()
        if not path.stem.endswith(sha(blob)):
            raise Problem('Контрольная сумма версии изменилась.')
        return blob

    def replace(self, files):
        self.snapshot()
        stage=self.space/('stage-'+secrets.token_hex(8))
        write_new(stage,files)
        if pack(collect(stage))!=pack(files):
            raise Problem('Проверка новых файлов не прошла.')
        old=self.space/('previous-'+secrets.token_hex(8))
        if self.work.exists():
            os.replace(self.work,old)
        try:
            os.replace(stage,self.work)
        except OSError:
            if old.exists():
                os.replace(old,self.work)
            raise
        return self.snapshot()
