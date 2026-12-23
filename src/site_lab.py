"""Repeatable local exercises use a fresh database and no provider credentials."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import secrets
from .site_store import db, publish, reserve, order, apply_verified, backup, Problem, previous


def expect(ok):
    if not ok:
        raise Problem('Контрольный пример не прошёл. Не публикуй сайт.')


def run(folder,name,spec,pay=False):
    folder.mkdir(mode=0o700,parents=True,exist_ok=False)
    path=folder/'lab.db'
    t=spec['times'][0]
    with db(path) as c:
        publish(c,name,spec)
    if pay:
        if not spec['deposit']:
            raise Problem('Проект без предоплаты.')
        with db(path) as c:
            oid=reserve(c,name,t,'TEST-A',secrets.token_hex(16))['id']
            c.execute("UPDATE orders SET payment='demo-payment' WHERE id=?",(oid,))
            good=dict(test=True,id='demo-payment',paid=True,status='succeeded',metadata={'order':oid},
                      amount=dict(value=str(spec['deposit'])+'.00',currency='RUB'))
            log=['Локальная имитация. Запросов в магазин нет.', 'Заказ '+oid+' · '+str(spec['deposit'])+' ₽']
            for title,changes in [('Отмена',dict(status='canceled')),('Ожидание',dict(status='pending')),
                    ('Другая сумма',dict(amount=dict(value='0.00',currency='RUB'))),
                    ('Другая валюта',dict(amount=dict(value=good['amount']['value'],currency='USD'))),
                    ('Чужой заказ',dict(metadata={'order':'other'})),('Чужой платёж',dict(id='other')),
                    ('Успех',{}),('Повтор',{})]:
                ok=apply_verified(c,oid,{**good,**changes})
                n=c.execute('SELECT count(*) FROM confirmations').fetchone()[0]
                expect(ok==(not changes) and n==int(ok))
                log.append(f'{title} · подтверждений {n}')
        return '\n'.join(log)
    def attempt(client,slot=t,cap=None):
        with db(path) as c:
            return reserve(c,name,slot,client,cap or secrets.token_hex(16))['id']
    def invalid(*args):
        try:
            attempt(*args)
        except Problem:
            return
        expect(False)
    invalid('TEST-X','')
    seats=spec['seats']
    cap=secrets.token_hex(16)
    if seats>1:
        oid=attempt('TEST-A',t,cap)
        expect(attempt('TEST-A',t,cap)==oid)
        for i in range(1,seats-1):
            attempt('TEST-'+str(i))
    def last(i):
        try:
            return attempt('TEST-LAST'+str(i))
        except Problem:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        wins=[v for v in pool.map(last,[1,2]) if v]
    expect(len(wins)==1)
    invalid('TEST-B')
    with db(path) as c:
        first=c.execute('SELECT * FROM orders ORDER BY rowid LIMIT 1').fetchone()
        expect(reserve(c,name,t,first['client'],first['capability'])['id']==first['id'])
        expect(c.execute('SELECT count(*) FROM orders').fetchone()[0]==seats)
    total=seats
    if len(spec['times'])>1:
        attempt('TEST-B',spec['times'][1])
        total+=1
    expect(backup(path,folder/'copy.db')==total)
    with db(path) as c:
        publish(c,name,{**spec,'title':spec['title'][:140]+' · другая версия'})
        publish(c,name,previous(c,name))
    with db(path) as c:
        expect(c.execute('SELECT count(*) FROM orders').fetchone()[0]==total)
        expect(order(c,first['id'])['slot']==t)
    return (f"Локальная SQLite · {name}\nПустое время отклонено. Повтор не создал дубль.\n"
            f"Из двух попыток на последнее место прошла одна.\n{t} · занято {seats} из {seats}. Следующей заявке отказано.\n"
            f"№ {first['id']} · {t} · "+('Ждёт предоплаты' if spec['deposit'] else 'Подтверждена')+
            f"\nПосле повторного открытия базы и возврата страницы записей — {total}. Копия проверена.\n"
            "Проверка логики приложения. Браузер и внешний сервер не проверялись.")
