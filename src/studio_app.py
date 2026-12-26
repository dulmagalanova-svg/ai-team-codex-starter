"""Local teaching application. Run only on loopback with fictitious data."""
from __future__ import annotations
from contextlib import closing
from datetime import datetime, timedelta, timezone
from html import escape
import json
import base64
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import urllib.request
from urllib.parse import parse_qs

LABELS={'shop':'Магазин','account':'Личный кабинет','course':'Мой курс',
        'crm':'Клиенты','booking':'Запись и календарь'}
LESSONS=['Выберите проект и сформулируйте цель.','Соберите первую страницу.','Проверьте результат на телефоне.']
CATALOG={'Керамика':1200,'Акварель':900}


class TestCheckout:
    """Optional YooKassa test store. Status comes from the provider, never the browser."""
    def __init__(self,shop,key,return_url):
        from urllib.parse import urlsplit
        url=urlsplit(return_url)
        if (not shop.isdigit() or not key.startswith('test_') or len(key)<12
                or url.scheme!='https' or not url.hostname or url.username or url.password):
            raise ValueError('Только тестовый магазин и HTTPS-страница возврата.')
        self.auth='Basic '+base64.b64encode((shop+':'+key).encode()).decode()
        self.url=return_url

    def call(self,payment='',payload=None,order=''):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):
                return None
        endpoint='https://api.yookassa.ru/v3/payments'
        if payment:
            if not re.fullmatch('[a-zA-Z0-9_-]{8,64}',payment):
                raise ValueError()
            endpoint+='/'+payment
        headers={'Authorization':self.auth,'Content-Type':'application/json'}
        if order:
            headers['Idempotence-Key']=order
        request=urllib.request.Request(endpoint,headers=headers,data=json.dumps(payload).encode() if payload else None)
        with urllib.request.build_opener(NoRedirect()).open(request,timeout=10) as result:
            return json.loads(result.read(65536))

    def check(self,order,price,payment):
        from urllib.parse import urlsplit
        amount={'value':str(price)+'.00','currency':'RUB'}
        if payment:
            response=self.call(payment)
        else:
            response=self.call(payload={'amount':amount,'capture':True,'metadata':{'order':order},
                          'confirmation':{'type':'redirect','return_url':self.url}},order=order)
        pid=response.get('id','')
        if (response.get('test') is not True or response.get('amount')!=amount or
                response.get('metadata',{}).get('order')!=order or (payment and pid!=payment)
                or not re.fullmatch('[a-zA-Z0-9_-]{8,64}',pid)):
            raise ValueError()
        if response.get('status')=='succeeded' and response.get('paid') is True:
            return pid,'Тестовая оплата подтверждена',''
        if response.get('status')!='pending':
            raise ValueError()
        url=response.get('confirmation',{}).get('confirmation_url','')
        if url:
            parsed=urlsplit(url)
            if parsed.scheme!='https' or not re.fullmatch(r'([a-z0-9-]+\.)*(yookassa|yoomoney)\.ru',parsed.hostname or ''):
                raise ValueError()
        return pid,'Ожидает тестовой оплаты',url


class App:
    def __init__(self, path, mode, password, checkout=None):
        if mode not in LABELS or len(password)<12:
            raise ValueError('Проверь тип проекта и учебный пароль от 12 символов.')
        self.path,self.mode,self.password=path,mode,password
        self.sessions={}
        self.checkout=checkout
        with closing(sqlite3.connect(path)) as c:
            c.execute('CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, kind TEXT, label TEXT, status TEXT, UNIQUE(kind,label))')
            c.execute('CREATE TABLE IF NOT EXISTS checkout(item INTEGER PRIMARY KEY, payment TEXT UNIQUE)')

    def change(self,c,data):
        label=data.get('label','').strip()
        if not label.isprintable() or not 1<=len(label)<=80:
            return 'Заполни поле.'
        mode=self.mode
        if mode=='shop':
            if label not in CATALOG:
                return 'Выбери товар.'
            price=CATALOG[label]
            label+=' · '+secrets.token_hex(16)
            status=f'{price} ₽ · учебный заказ, без списания'
        elif mode=='course':
            if label not in LESSONS:
                return 'Урок не найден.'
            status='Пройден'
        elif mode=='booking':
            try:
                dt=datetime.strptime(label,'%Y-%m-%dT%H:%M')
                if dt.minute or dt<=datetime.now(timezone.utc).replace(tzinfo=None):
                    raise ValueError()
                label=dt.strftime('%Y-%m-%dT%H:%M')
            except ValueError:
                return 'Нужен будущий час без минут, UTC.'
            status='Занято'
        elif mode=='account':
            c.execute("INSERT INTO items(kind,label,status) VALUES ('account','Имя',?) ON CONFLICT(kind,label) DO UPDATE SET status=excluded.status",(label,))
            return 'Профиль сохранён.'
        else:
            status=data.get('stage','Новый')
            if status not in ['Новый','В работе','Завершён']:
                return 'Выбери статус.'
            c.execute('INSERT INTO items(kind,label,status) VALUES (?,?,?) ON CONFLICT(kind,label) DO UPDATE SET status=excluded.status',(mode,label,status))
            return 'Карточка сохранена.'
        added=c.execute('INSERT OR IGNORE INTO items(kind,label,status) VALUES (?,?,?)',(mode,label,status))
        return 'Сохранено.' if added.rowcount else 'Эта запись уже есть.'

    def calendar(self,rows):
        lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Coder//Demo//RU']
        for idx,label,_ in rows:
            d=datetime.strptime(label,'%Y-%m-%dT%H:%M')
            lines+=['BEGIN:VEVENT',f'UID:demo-{idx}@localhost',
                    datetime.now(timezone.utc).strftime('DTSTAMP:%Y%m%dT%H%M%SZ'),
                    d.strftime('DTSTART:%Y%m%dT%H%M%SZ'),
                    (d+timedelta(hours=1)).strftime('DTEND:%Y%m%dT%H%M%SZ'),
                    'SUMMARY:Учебная запись','END:VEVENT']
        return '\r\n'.join(lines+['END:VCALENDAR',''])

    def __call__(self,env,start):
        headers=[('Cache-Control','no-store'),('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'")]
        def reply(content,code='200 OK',typ='text/html'):
            start(code,headers+[('Content-Type',typ+'; charset=utf-8')])
            return [content.encode()]
        if env.get('HTTP_HOST') not in ('127.0.0.1:8765','localhost:8765'):
            return reply('Только локальный доступ','403 Forbidden')
        data={}
        post=env['REQUEST_METHOD']=='POST'
        if post:
            if env.get('HTTP_ORIGIN')!='http://'+env['HTTP_HOST']:
                return reply('Отклонено','403 Forbidden')
            size=env.get('CONTENT_LENGTH','')
            if not size.isdigit() or not 0<int(size)<=4096:
                return reply('Неверные данные','400 Bad Request')
            data={k:v[0] for k,v in parse_qs(env['wsgi.input'].read(int(size)).decode('utf8','replace')).items()}
        now=time.monotonic()
        self.sessions={k:v for k,v in self.sessions.items() if v[0]>now}
        match=re.search(r'(?:^|; *)demo=([0-9a-f]{48})(?:;|$)',env.get('HTTP_COOKIE',''))
        token=match[1] if match else ''
        if post and secrets.compare_digest(data.get('password','').encode(),self.password.encode()):
            token=secrets.token_hex(24)
            self.sessions[token]=(now+1800,secrets.token_hex(24))
            headers.append(('Set-Cookie','demo='+token+'; HttpOnly; SameSite=Strict; Path=/'))
            post=False
        shell="""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{margin:7vh auto;padding:24px;max-width:680px;background:#f6f7f0;color:#153a34;font:18px/1.5 system-ui}input,select,button{padding:12px;border:1px solid #879e95;border-radius:12px;margin:6px;max-width:90%;font:inherit}button{background:#154f45;color:white}li{padding:12px 0;border-bottom:1px solid #becac2;overflow-wrap:anywhere}</style>Учебная версия · только тестовые данные<h1>"""+LABELS[self.mode]+'</h1>'
        if token not in self.sessions:
            return reply(shell+'<form method="post"><label>Пароль <input type="password" name="password"></label><button>Войти</button></form>')
        csrf=self.sessions[token][1]
        msg=''
        with closing(sqlite3.connect(self.path)) as c, c:
            if post:
                if data.get('csrf')!=csrf:
                    return reply('Обновите страницу','403 Forbidden')
                if data.get('logout'):
                    self.sessions.pop(token)
                    return reply(shell+'Вы вышли. <a href="/">Войти снова</a>')
                if self.mode=='shop' and self.checkout and data.get('pay'):
                    row=c.execute("SELECT id,label FROM items WHERE kind='shop' AND id=?",(data['pay'],)).fetchone()
                    if not row:
                        return reply('Заказ не найден','404 Not Found')
                    item,order=row
                    title,identifier=order.split(' · ')
                    previous=c.execute('SELECT payment FROM checkout WHERE item=?',(item,)).fetchone()
                    try:
                        pid,status,url=self.checkout.check(identifier,CATALOG[title],previous[0] if previous else '')
                        c.execute('INSERT OR IGNORE INTO checkout VALUES (?,?)',(item,pid))
                        if c.execute('SELECT payment FROM checkout WHERE item=?',(item,)).fetchone()!=(pid,):
                            raise ValueError()
                        c.execute('UPDATE items SET status=? WHERE id=?',(status,item))
                        msg=status
                        if url:
                            msg+=' · <a rel="noreferrer" href="'+escape(url)+'">Открыть тестовую оплату</a>'
                    except (ValueError,TypeError,KeyError,OSError,AttributeError):
                        msg='Оплата не подтверждена. Проверь тестовый магазин.'
                else:
                    msg=self.change(c,data)
            rows=c.execute('SELECT id,label,status FROM items WHERE kind=? ORDER BY label',(self.mode,)).fetchall()
        if env['PATH_INFO']=='/calendar.ics' and self.mode=='booking':
            return reply(self.calendar(rows),typ='text/calendar')
        form=f'<form method="post"><input type="hidden" name="csrf" value="{csrf}">'
        if self.mode in ('shop','course'):
            entries=CATALOG if self.mode=='shop' else LESSONS
            controls=''.join(form+escape(item)+(f' · {CATALOG[item]} ₽' if self.mode=='shop' else '')+
                              '<button name="label" value="'+escape(item)+'">'+('Заказать' if self.mode=='shop' else 'Пройти')+'</button></form>' for item in entries)
            if self.mode=='course':
                controls+=f'<p>Пройдено {len(rows)} из {len(LESSONS)}</p>'
        else:
            fields={'account':'Имя <input name="label">','booking':'Начало в UTC <input type="datetime-local" step="3600" name="label">',
                    'crm':'Код клиента <input name="label"><select name="stage"><option>Новый</option><option>В работе</option><option>Завершён</option></select>'}
            controls=form+fields[self.mode]+'<button>Сохранить</button></form>'
            if self.mode=='booking':
                controls+='<a href="/calendar.ics">Скачать календарь</a>'
        records=''
        for idx,k,v in rows:
            action=''
            if self.mode=='shop' and self.checkout and v!='Тестовая оплата подтверждена':
                action=form+f'<button name="pay" value="{idx}">Тестовая оплата / проверить</button></form>'
            records+='<li>'+escape(k)+' · '+escape(v)+action+'</li>'
        return reply(shell+controls+'<p>'+msg+'</p><ul>'+records+'</ul>'+form+'<button name="logout" value="1">Выйти</button></form>')


if __name__=='__main__':
    from wsgiref.simple_server import make_server
    mode=json.loads(Path(__file__).with_name('mode.json').read_text())['mode']
    folder=Path.home()/'.coder-demo'/Path(__file__).resolve().parents[2].name
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    from getpass import getpass
    import sys
    store=None
    if mode=='shop' and '--test-store' in sys.argv:
        store=TestCheckout(input('ID тестового магазина: '),getpass('Тестовый ключ: '),input('Свой HTTPS-адрес возврата: '))
    app=App(folder/(mode+'.db'),mode,getpass('Учебный пароль от 12 символов: '),store)
    print('Открой http://127.0.0.1:8765')
    with make_server('127.0.0.1',8765,app) as server:
        server.serve_forever()
