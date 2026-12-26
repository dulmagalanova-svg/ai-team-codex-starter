"""Owner media for Codex CLI, offline HTML and versioned site previews."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time

from .file_exchange import check_file_size, FileExchangeError
from .site_store import Problem, checked

MAX_COUNT = 10
MAX_PIXELS = 32_000_000
BAD = 'Не удалось прочитать изображение. Пришли статичное JPG, PNG или WebP до 20 МБ и 32 Мп.'
HEIF = 'Для HEIC нужен heif-convert или pillow-heif. Можно отправить обычное фото в Telegram.'
MARKER = re.compile(r'\[\[PHOTO:(\d{1,2})\]\]')


def support():
    try:
        from PIL import Image, features
        return features.check('webp') and features.check('jpg') and features.check('zlib')
    except ImportError:
        return False


def normalize(path):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise Problem('На сервере нужен Pillow. Для Ubuntu выполни apt-get install python3-pil.')
    formats = ['JPEG','PNG','WEBP']
    with path.open('rb') as f:
        header = f.read(12)
    if header[4:8] == b'ftyp' and header[8:] in (b'heic', b'heix', b'mif1', b'hevc'):
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
            formats.append('HEIF')
        except ImportError:
            tool = shutil.which('heif-convert')
            if not tool:
                raise Problem(HEIF)
            output = path.with_suffix('.png')
            subprocess.run([tool,str(path),str(output)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20,check=True)
            path = output
    with Image.open(path,formats=formats) as source:
        if source.width * source.height > MAX_PIXELS or getattr(source,'is_animated',False):
            raise Problem(BAD)
        source.thumbnail((1600,1600))
        alpha = 'A' in source.getbands() or 'transparency' in source.info
        photo = ImageOps.exif_transpose(source).convert('RGBA' if alpha else 'RGB')
        photo.info.clear()
        for edge in (1600,1200,900,640,420):
            photo.thumbnail((edge,edge))
            out = io.BytesIO()
            photo.save(out,format='PNG' if alpha else 'JPEG',quality=84)
            if out.tell() <= 800_000:
                return ('png' if alpha else 'jpg'), out.getvalue()
    raise Problem(BAD)


def save(path, data):
    tmp = path.parent / ('.media-' + secrets.token_hex(12))
    with tmp.open('xb') as f:
        tmp.chmod(0o600)
        f.write(data)
    os.replace(tmp,path)


def read(path):
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


class Photos:
    def __init__(self, runtime):
        self.bot = runtime.telegram
        self.root = runtime.state_dir / ('photos-' + str(getattr(self.bot,'owner_id',0)))
        self.last = self.root / 'latest.json'
        self.inbox = runtime.workspace / 'inbox'

    def directory(self):
        for folder in (self.root,self.inbox):
            if folder.is_symlink():
                raise Problem('Папка снимков не должна быть ссылкой.')
            folder.mkdir(mode=0o700,parents=True,exist_ok=True)

    def receive(self, update):
        self.directory()
        previous = read(self.last)
        same = update.album and previous.get('group') == update.album
        if previous.get('uid') == update.update_id:
            return previous
        # Never apply yesterday's selection if the new album is corrupt.
        # Saved drafts keep their own immutable references.
        save(self.last, b'{}')
        items = previous['items'] if same else []
        if not 1 <= len(items)+len(update.images) <= MAX_COUNT:
            raise Problem('Пришли до десяти фотографий одним альбомом.')
        # Only commit a new selection after every item has decoded successfully.
        pending = []
        for fid, size, name in update.images:
            try:
                check_file_size(size)
                with tempfile.TemporaryDirectory() as work:
                    raw = Path(work)/'input.heic'
                    self.bot.download_document(fid,raw)
                    check_file_size(raw.stat().st_size)
                    ext, data = normalize(raw)
            except Problem:
                raise
            except FileExchangeError:
                raise Problem('Размер каждого изображения должен быть до 20 МБ.')
            except Exception:
                raise Problem(BAD)
            key = hashlib.sha256(data).hexdigest()+'.'+ext
            label = re.sub(r'[^\w.() -]', '_', Path(name).name)[:80]
            items.append([key,label])
            pending.append((key,data))
        for key,data in pending:
            save(self.root/key,data)
            save(self.inbox/key,data)
        info = dict(group=update.album,items=items,at=time.time(),uid=update.update_id,
                    caption=update.text)
        save(self.last, json.dumps(info).encode())
        return info

    def items(self):
        return read(self.last).get('items',[])

    def paths(self):
        paths = []
        for key,_ in self.items():
            path = self.inbox/key
            if (path.is_symlink() or self.inbox.is_symlink() or not path.is_file()
                    or path.stat().st_size>800_000 or path.stat().st_nlink!=1
                    or hashlib.sha256(path.read_bytes()).hexdigest()!=key.split('.')[0]):
                raise Problem('Файл снимка изменился. Пришли фото ещё раз.')
            paths.append(path)
        return paths

    def context(self, text, uid):
        recent = read(self.last)
        if not recent or time.time()-recent['at'] > 86400:
            return []
        if (uid == recent['uid'] or
                (time.time()-recent['at'] < 600 and not recent['caption'] and uid == recent['uid']+1)
                or re.search(r'фото|сним|картин|изображ|кадр|галере|логотип|облож|альбом|photo|image|первую|вторую',text,re.I)):
            return self.paths()
        return []

    def key(self, number):
        items = self.items()
        if not re.fullmatch(r'[1-9]|10',number) or int(number)>len(items):
            raise Problem('Нет такого номера в последней подборке. Проверь /photos.')
        return items[int(number)-1][0]

    def uri(self, key):
        data = (self.root/key).read_bytes()
        if hashlib.sha256(data).hexdigest()!=key.split('.')[0]:
            raise Problem('Снимок изменён. Пришли его заново.')
        typ = 'png' if key.endswith('.png') else 'jpeg'
        return 'data:image/'+typ+';base64,'+base64.b64encode(data).decode('ascii')

    def offline(self,path):
        if path.suffix.lower() not in ('.html','.htm') or not self.last.is_file():
            return path
        raw = path.read_bytes()
        if b'[[PHOTO:' not in raw:
            return path
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError:
            raise Problem('Для вставки фотографий сохрани HTML в UTF-8.')
        matches = list(MARKER.finditer(text))
        if not matches or len(matches)>24 or '[[PHOTO:' in MARKER.sub('',text):
            raise Problem('Проверь номера фотографий и число вставок в HTML.')
        html = MARKER.sub(lambda m:self.uri(self.key(m[1])),text).encode()
        check_file_size(len(html))
        # Keep the exported file portable across future changes of selection.
        save(path,html)
        return path

    def compose(self,name,spec,changes=''):
        manifest = self.root / ('site-'+name+'.json')
        slots = read(manifest)
        if changes:
            self.directory()
            for item in changes.split():
                slot, sep, values = item.partition('=')
                if slot not in ('cover','background','logo','gallery') or not sep:
                    raise Problem('Пример команды /site photos lime cover=1 gallery=2,3')
                if values=='-':
                    slots.pop(slot,None)
                    continue
                numbers = values.split(',')
                if len(numbers) > (10 if slot=='gallery' else 1):
                    raise Problem('Для обложки, логотипа и фона выбери по одному номеру.')
                slots[slot] = [self.key(n) for n in numbers]
        result = dict(spec)
        if slots:
            result['photos'] = {k:[self.uri(key) for key in keys] for k,keys in slots.items()}
        checked(result)
        if changes:
            save(manifest,json.dumps(slots).encode())
        return result
