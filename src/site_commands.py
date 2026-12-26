from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from contextlib import closing
from .site_store import EXAMPLES, NAME, Problem, encoded, checked
from .site_web import page
from .site_lab import run
from .site_ops import Host

HELP="""Coder Sites 1.0 · учебный режим · /studio
/photos — номера снимков последней отправки
/site photos lime cover=1 gallery=2,3 — добавить обложку и галерею
/site photos lime logo=1 background=2 — логотип и фон. Для снятия обложки cover=-
/doctor — проверка рабочей папки
/site new lime или /site new clay — проект и задание
/site preview lime — HTML для проверки
/site title lime Новый заголовок — правка с сохранением версии
/site set lime {"brand":"Студия"} — обновить параметры проекта
/site test lime — база и возврат
/site paytest lime — имитация оплаты
/site status — сервер и домен
После отдельной настройки Ubuntu
/site dns · /site server · /site publish lime
/site verify lime · /site orders lime · /site backup
/site on lime · /site off lime — только тестовый магазин
/site rollback lime · /site hide lime
/site cancel — отменить запрос до выполнения"""
OPS={'publish','rollback','hide','on','off','server','dns'}
LOCAL={'new','title','set','test','paytest','preview','brief','photos'}
READ={'orders','verify','backup'}


def safe_dir(parent,name):
    folder=parent/name
    if folder.is_symlink() or folder.resolve().parent!=parent.resolve():
        raise Problem('Недопустимый путь.')
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    return folder


def read_spec(folder):
    f=folder/'site.json'
    if f.is_symlink() or not f.is_file() or f.stat().st_size>32768 or f.stat().st_nlink!=1:
        raise Problem('Не найден обычный файл site.json в папке проекта.')
    spec=json.loads(f.read_text(encoding='utf-8'))
    if isinstance(spec,dict) and 'photos' in spec:
        raise Problem('Добавляй фотографии через /site photos.')
    return checked(spec)


class Commands:
    def __init__(self,runtime):
        self.bot=runtime.telegram
        self.photos=runtime.photos
        self.state=runtime.state_dir
        self.space=runtime.workspace
        self.owner=getattr(self.bot,'owner_id',None)
        self.host=Host(self.state,self.owner)

    def send_file(self,name,data):
        path=safe_dir(self.space,'outbox')/name
        with path.open('x',encoding='utf-8') as f:
            f.write(data)
        self.bot.send_document(path,'Учебный проект · '+name)

    def local(self,op,name,value):
        sites=safe_dir(self.space,'sites')
        path=sites/name
        if path.is_symlink():
            raise Problem('Папка проекта не должна быть ссылкой.')
        if op=='new':
            if path.exists():
                raise Problem('Проект уже существует. Открой /site brief '+name+' или выбери другое имя.')
            path.mkdir(mode=0o700)
            base=EXAMPLES.get(name,dict(EXAMPLES['clay'],brand=name,title='Моё занятие',intro='Выбери удобное время.'))
            with (path/'site.json').open('x',encoding='utf-8') as f:
                f.write(encoded(base))
        if not path.is_dir():
            raise Problem('Сначала создай проект командой /site new '+name)
        spec=read_spec(path)
        stamp=secrets.token_hex(5)
        if op in ('new','brief'):
            text=(f"{spec['brand']} · {spec['title']}\n{spec['intro']}\n{spec['day']} · "+', '.join(spec['times'])+
                  f"\nМест на одно время — {spec['seats']}\nЦена {spec['price']} ₽. Предоплата {spec['deposit']} ₽. "
                  f"Остаток {spec['price']-spec['deposit']} ₽.\nПовторная отправка не занимает второе место. "
                  "После заполнения группы новые заявки отклоняются.\n"+
                  ('Подтверждение после проверки тестовой предоплаты.' if spec['deposit'] else 'Подтверждение при записи.'))
            self.send_file(f'{name}-brief-{stamp}.txt',text)
            return f'Проект {name} · задание отправлено. Далее /site preview {name}'
        if op in ('title','set'):
            try:
                changes={'title':value} if op=='title' else json.loads(value)
                if not isinstance(changes,dict) or not changes or 'photos' in changes:
                    raise ValueError()
            except ValueError:
                raise Problem('Укажи изменения в формате JSON. Посмотри пример /site.')
            new=encoded({**spec,**changes})
            with (path/('before-'+stamp+'.json')).open('x',encoding='utf-8') as f:
                f.write(encoded(spec))
            stage=path/('edit-'+stamp+'.json')
            with stage.open('x',encoding='utf-8') as f:
                f.write(new)
            os.replace(stage,path/'site.json')
            spec=read_spec(path)
        spec=self.photos.compose(name,spec,value if op=='photos' else '')
        if op in ('title','set','preview','photos'):
            self.send_file(f'{name}-{stamp}.html',page(spec,True))
            return 'HTML отправлен. Это локальный просмотр. Журнал и магазин не подключены к файлу.'
        report=run(self.state/'site-lab'/stamp,name,spec,op=='paytest')
        self.send_file(f'{name}-{op}-{stamp}.txt',report)
        return report

    def intent(self,op,name):
        spec=None
        if op=='publish':
            sites=safe_dir(self.space,'sites')
            path=sites/name
            if path.is_symlink():
                raise Problem('Папка проекта не должна быть ссылкой.')
            spec=self.photos.compose(name,read_spec(path))
        return self.host.plan(op,name,spec),spec

    def execute(self,text,uid):
        args=text.split(maxsplit=3)
        if text=='/doctor':
            folder=safe_dir(self.space,'outbox')
            probe=folder/('.probe-'+secrets.token_hex(6))
            with probe.open('x',encoding='utf-8') as f:
                f.write('OK')
            if probe.read_text()!='OK':
                raise Problem('Рабочая папка недоступна.')
            from .photos import support
            info='фото JPG, PNG, WebP доступны' if support() else 'проверь python3-pil и поддержку WebP'
            return 'Coder Sites 1.0 · '+info+'. Запись в outbox доступна. Подключение Codex и хостинга проверяются отдельно. /site · /studio'
        if text in ('/site','/site help'):
            return HELP
        if text=='/site status':
            return self.host.info()
        if text=='/site cancel':
            return 'Ожидающие действия отменены.'
        if len(args)<2 or args[0]!='/site':
            return HELP
        op=args[1]
        if op in ('server','dns','backup') and len(args)==2:
            name=''
        elif op=='confirm' and len(args)==3:
            return self.confirm(args[2],uid)
        elif (len(args)==(4 if op in ('title','set','photos') else 3) and op in (OPS|LOCAL|READ)-{'server','dns','backup'}
              and re.fullmatch(NAME,args[2]) and args[2]!='payment-event'):
            name=args[2]
        else:
            return 'Команда не распознана. Отправь /site для списка.'
        if op in LOCAL:
            return self.local(op,name,args[3] if len(args)>3 else '')
        if op in READ:
            return self.host.view(op,name)
        plan,spec=self.intent(op,name)
        nonce=secrets.token_hex(6)
        with closing(sqlite3.connect(self.state/'site-approval.db')) as conn,conn:
            conn.execute('CREATE TABLE IF NOT EXISTS pending(id INTEGER PRIMARY KEY, owner INTEGER, op TEXT, name TEXT, plan TEXT, expires INTEGER, nonce TEXT, request INTEGER)')
            conn.execute('INSERT OR REPLACE INTO pending VALUES (1,?,?,?,?,?,?,?)',
                (self.owner,op,name,plan,int(time.time())+300,hashlib.sha256(nonce.encode()).hexdigest(),uid))
        summary=''
        if spec:
            summary='\n'+encoded({k:v for k,v in spec.items() if k!='photos'})
            if spec.get('photos'):
                summary+='\nФото станут публичными. Проверь вложение. Снимков в макете — '+str(sum(map(len,spec['photos'].values())))
            self.send_file(name+'-review-'+secrets.token_hex(5)+'.html',page(spec,True))
        return plan+summary+'\nПроверь действие. Следующим сообщением в течение 5 минут отправь\n/site confirm '+nonce+'\nДля отмены /site cancel'

    def invalidate(self):
        path=self.state/'site-approval.db'
        if path.exists():
            with closing(sqlite3.connect(path)) as conn,conn:
                conn.execute("UPDATE pending SET expires=0 WHERE id=1")

    def confirm(self,nonce,uid):
        path=self.state/'site-approval.db'
        if not path.exists():
            raise Problem('Нет активного подтверждения.')
        with closing(sqlite3.connect(path)) as conn,conn:
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute('SELECT owner,op,name,plan,expires,nonce,request FROM pending WHERE id=1').fetchone()
            conn.execute('UPDATE pending SET expires=0 WHERE id=1')
        if (not row or row[0]!=self.owner or row[4]<=time.time() or row[6]>=uid
                or not secrets.compare_digest(row[5],hashlib.sha256(nonce.encode()).hexdigest())):
            raise Problem('Подтверждение недействительно. Запроси действие заново.')
        plan,spec=self.intent(row[1],row[2])
        if plan!=row[3]:
            raise Problem('Версия изменилась. Сначала проверь новый вариант.')
        return self.host.execute(row[1],row[2],spec)

    def route(self,update):
        text=update.text.strip()
        direct=not update.voice_file_id and not update.document_file_id and not update.images
        if not (direct and text.startswith('/site confirm ') and len(text.split())==3):
            self.invalidate()
        if not direct or not text.startswith(('/site','/doctor')):
            return False
        try:
            answer=self.execute(text,update.update_id)
        except Problem as ex:
            answer=str(ex)
        except Exception:
            answer='Не удалось завершить действие. Проверь состояние проекта и сервера перед повтором. /site'
        self.bot.send(answer)
        return True
