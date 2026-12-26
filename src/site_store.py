"""Fixed booking schema. No commands or executable content come from the project."""
from __future__ import annotations
from contextlib import contextmanager, closing
import hashlib
import json
import re
import secrets
import sqlite3

NAME = r'[a-z][a-z0-9-]{0,27}'
EXAMPLES = {
    'lime':dict(title='Маникюр у Ани', brand='Лайм', day='Суббота',
                times=['11:00','13:00'], seats=1, price=2000, deposit=500, color='#235747',
                intro='Маникюр за 60 минут. Выбери удобное время.'),
    'clay':dict(title='Слепи чашку своими руками', brand='Керамика', day='Суббота',
                times=['12:00'], seats=6, price=0, deposit=0, color='#894732',
                intro='Мастер-класс для начинающих. Все материалы уже в студии.'),
}


class Problem(Exception):
    """Only fixed, user-safe explanations belong here."""


def checked(spec):
    if not isinstance(spec,dict) or spec.keys()-{'photos'}!=EXAMPLES['lime'].keys():
        raise Problem('Проверь поля site.json по примеру lime.')
    photos=spec.get('photos',{})
    if not isinstance(photos,dict) or photos.keys()-{'cover','background','gallery','logo'}:
        raise Problem('Проверь расположение фотографий.')
    for slot,items in photos.items():
        if not isinstance(items,list) or not 1<=len(items)<=(10 if slot=='gallery' else 1):
            raise Problem('Проверь количество снимков.')
        for uri in items:
            if (not isinstance(uri,str) or len(uri)>1_070_000 or
                    not re.fullmatch(r'data:image/(?:jpeg|png);base64,[A-Za-z0-9+/]+={0,2}',uri)):
                raise Problem('Проверь формат снимка.')
    for field in ('brand','title','day','intro'):
        value=spec[field]
        if not isinstance(value,str) or not 1<=len(value.strip())<=180 or not value.isprintable():
            raise Problem('Проверь название, описание и день.')
    if not isinstance(spec['color'],str) or not re.fullmatch('#[a-fA-F0-9]{6}',spec['color']):
        raise Problem('Укажи цвет в формате #235747.')
    times=spec['times']
    if (not isinstance(times,list) or not 1<=len(times)<=12 or
        any(not isinstance(t,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',t) for t in times)
        or len(set(times))!=len(times)):
        raise Problem('Проверь список времени.')
    if (any(type(spec[f]) is not int for f in ('seats','price','deposit')) or
            not 1<=spec['seats']<=50 or not 0<=spec['deposit']<=spec['price']<=100000):
        raise Problem('Проверь число мест, стоимость и предоплату.')
    return spec


def encoded(spec):
    return json.dumps(checked(spec),ensure_ascii=False,sort_keys=True)


def digest(spec):
    return hashlib.sha256(encoded(spec).encode()).hexdigest()


@contextmanager
def db(path):
    with closing(sqlite3.connect(path,timeout=8)) as c:
        c.row_factory=sqlite3.Row
        with c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE TABLE IF NOT EXISTS sites (name TEXT PRIMARY KEY, version INTEGER, pay INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0)')
            c.execute('CREATE TABLE IF NOT EXISTS versions (id INTEGER PRIMARY KEY, name TEXT, spec TEXT)')
            c.execute('''CREATE TABLE IF NOT EXISTS orders (
             id TEXT PRIMARY KEY, name TEXT NOT NULL, slot TEXT, client TEXT, amount INTEGER,
             status TEXT, payment TEXT UNIQUE, capability TEXT UNIQUE, UNIQUE(name,client))''')
            c.execute('CREATE TABLE IF NOT EXISTS confirmations (id TEXT PRIMARY KEY)')
            yield c


def active(c,name,include_hidden=False):
    row=c.execute('SELECT spec,pay,version FROM sites JOIN versions ON version=id AND sites.name=versions.name WHERE sites.name=? AND (hidden=0 OR ?)',(name,include_hidden)).fetchone()
    if not row:
        raise Problem('У проекта нет опубликованной версии.')
    return checked(json.loads(row['spec'])),bool(row['pay']),row['version']


def publish(c,name,spec):
    old=c.execute('SELECT version FROM sites WHERE name=?',(name,)).fetchone()
    if old:
        prev,_,version=active(c,name,True)
        c.execute('UPDATE sites SET hidden=0 WHERE name=?',(name,))
        if encoded(prev)==encoded(spec):
            return version
        if any(prev[k]!=spec[k] for k in ('times','day','seats','price','deposit')) and c.execute(
            'SELECT 1 FROM orders WHERE name=? LIMIT 1',(name,)).fetchone():
            raise Problem('Есть заявки. Для другого расписания или цены создай отдельный проект.')
    ver=c.execute('INSERT INTO versions(name,spec) VALUES (?,?)',(name,encoded(spec))).lastrowid
    c.execute('INSERT INTO sites(name,version) VALUES (?,?) ON CONFLICT(name) DO UPDATE SET version=excluded.version',(name,ver))
    return ver


def previous(c,name):
    spec,_,n=active(c,name)
    row=c.execute('SELECT spec FROM versions WHERE name=? AND id<? ORDER BY id DESC LIMIT 1',(name,n)).fetchone()
    if not row:
        raise Problem('Нет предыдущей версии.')
    return checked(json.loads(row['spec']))


def order(c,oid):
    return c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()


def reserve(c,name,slot,client,cap):
    spec,_,_=active(c,name)
    if slot not in spec['times'] or not isinstance(client,str) or not re.fullmatch(r'TEST-[A-Z0-9]{1,10}',client):
        raise Problem('Выбери время и учебный код вида TEST-A.')
    if not isinstance(cap,str) or not re.fullmatch('[a-f0-9]{32}',cap):
        raise Problem('Обнови страницу.')
    old=c.execute('SELECT * FROM orders WHERE capability=?',(cap,)).fetchone()
    if old and (old['name'],old['client'],old['slot'])==(name,client,slot):
        return old
    if old or c.execute('SELECT 1 FROM orders WHERE name=? AND client=?',(name,client)).fetchone():
        raise Problem('Код уже использован. Проверь прежнюю заявку.')
    count=c.execute('SELECT count(*) FROM orders WHERE name=? AND slot=?',(name,slot)).fetchone()[0]
    if count>=spec['seats']:
        raise Problem('Свободных мест нет. Выбери другое время.')
    oid=secrets.token_hex(8)
    c.execute('INSERT INTO orders VALUES (?,?,?,?,?,?,NULL,?)',
              (oid,name,slot,client,spec['deposit'],'waiting' if spec['deposit'] else 'confirmed',cap))
    return order(c,oid)


def apply_verified(c,oid,remote):
    """Only use with a payment fetched by server, never with notification JSON."""
    row=order(c,oid)
    if not row or not row['payment'] or not row['amount']:
        return False
    if (remote.get('id')!=row['payment'] or remote.get('test') is not True
        or remote.get('status')!='succeeded' or remote.get('paid') is not True
        or remote.get('metadata',{}).get('order')!=oid
        or remote.get('amount',{}).get('currency')!='RUB'
        or remote.get('amount',{}).get('value')!=str(row['amount'])+'.00'):
        return False
    if row['status']=='waiting':
        c.execute('INSERT INTO confirmations VALUES (?)',(oid,))
        c.execute("UPDATE orders SET status='confirmed' WHERE id=?",(oid,))
    return True


def backup(path,target):
    with closing(sqlite3.connect(path)) as src,closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise Problem('Копия базы не прошла проверку.')
        return dst.execute('SELECT count(*) FROM orders').fetchone()[0]
