"""Extract short text previews. Keep binary uploads as data."""
from __future__ import annotations
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile
import xml.etree.ElementTree as ET

from .site_store import Problem
from .photos import save, normalize

AUDIO={'.mp3','.m4a','.ogg','.oga','.opus','.wav','.flac','.aac'}
VIDEO={'.mp4','.mov','.webm','.mkv'}
MEDIA=AUDIO|VIDEO


def execute(command,limit=25):
    try:
        with tempfile.TemporaryFile() as output:
            subprocess.run(command,stdout=output,stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           env={'PATH':os.defpath,'LANG':'C.UTF-8'},timeout=limit,check=True)
            output.seek(0)
            return output.read(65536).decode('utf-8','replace')
    except (OSError,subprocess.SubprocessError):
        raise Problem('Не удалось прочитать файл. Проверь формат и установленные программы.')


def office(path):
    try:
        with zipfile.ZipFile(path) as a:
            if len(a.infolist())>1000 or sum(m.file_size for m in a.infolist())>32*1024**2:
                raise Problem('Слишком большой офисный документ.')
            def xml(part):
                data=a.read(part)
                if b'<!' in data or b'\x00' in data:
                    raise Problem('Неподдерживаемая структура документа.')
                return ET.fromstring(data)
            if path.suffix.lower()=='.docx':
                return '\n'.join(''.join(n.text or '' for n in p.iterfind('.//{*}t'))
                                 for p in xml('word/document.xml').iterfind('.//{*}p'))[:16000]
            strings=[]
            if 'xl/sharedStrings.xml' in a.namelist():
                strings=[''.join(t.itertext()) for t in xml('xl/sharedStrings.xml')]
            lines=[]
            for name in sorted(n for n in a.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml'))[:8]:
                lines.append(name)
                for row in xml(name).iterfind('.//{*}row'):
                    cells=[]
                    for c in row.findall('{*}c')[:50]:
                        value=c.findtext('{*}v','')
                        if c.get('t')=='s':
                            value=strings[int(value)]
                        elif c.get('t')=='inlineStr':
                            value=''.join(c.itertext())
                        elif c.find('{*}f') is not None and not value:
                            value='[формула]'
                        cells.append(c.get('r','')+'='+value[:500])
                    lines.append(' | '.join(cells))
                    if len(lines)>=250:
                        break
            return '\n'.join(lines)[:16000]
    except (KeyError,ValueError,RuntimeError,zipfile.BadZipFile,IndexError,ET.ParseError):
        raise Problem('Документ повреждён или защищён паролем.')


def extract(path):
    ext=path.suffix.lower()
    if ext in ('.docx','.xlsx'):
        return office(path)
    if ext=='.pdf' and shutil.which('pdftotext'):
        return execute(['pdftotext','-f','1','-l','25',str(path),'-'])[:16000]
    if ext=='.doc' and shutil.which('antiword'):
        return execute(['antiword',str(path)])[:16000]
    if ext=='.xls' and shutil.which('xls2csv'):
        return execute(['xls2csv',str(path)])[:16000]
    if ext in ('.txt','.csv','.md'):
        return path.read_bytes()[:16000].decode('utf-8','replace')
    return ''


def media(path):
    # No playlists, input URLs, user-provided options, or external media references.
    video=path.suffix.lower() in VIDEO
    whitelist='mov,matroska,webm,ogg,wav,flac,mp3,aac'
    options=['-protocol_whitelist','file','-format_whitelist',whitelist]
    duration=execute(['ffprobe','-v','error',*options,'-show_entries','format=duration',
                      '-of','default=noprint_wrappers=1:nokey=1',str(path)]).strip()
    try:
        seconds=float(duration)
        if not 0<seconds<=3600:
            raise ValueError()
    except ValueError:
        raise Problem('Нужна запись известной длины до одного часа.')
    ff=['ffmpeg','-nostdin','-v','error','-threads','1',*options]
    frames=[]
    with tempfile.TemporaryDirectory() as d:
        if video:
            for i,fraction in enumerate((0,.35,.72)):
                frame=Path(d)/f'{i}.jpg'
                execute(ff+['-ss',str(seconds*fraction),'-i',str(path),'-frames:v','1',
                            '-vf','scale=640:640:force_original_aspect_ratio=decrease',str(frame)])
                if frame.exists():
                    ext,data=normalize(frame)
                    dst=path.with_name(path.stem+f'-{i}.'+ext)
                    save(dst,data)
                    frames.append(dst)
            if not frames:
                raise Problem('Не удалось извлечь кадр.')
        audio=Path(d)/'audio.ogg'
        try:
            execute(ff+['-i',str(path),'-t','300','-vn','-ac','1','-ar','16000','-c:a','libopus',
                        '-b:a','32k',str(audio)],45)
        except Problem:
            if not frames:
                raise
            return seconds,frames,None
        target=path.with_name(path.stem+'-speech.ogg')
        save(target,audio.read_bytes())
        return seconds,frames,target
