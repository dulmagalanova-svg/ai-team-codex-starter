"""Provider adapters. Only fixed HTTPS origins, no forwarded redirects."""
from __future__ import annotations
import base64
import ipaddress
import json
import re
import urllib.request
from urllib.parse import urlparse
from .site_store import Problem, db, order, active, apply_verified


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kw):
        return None


def api(url, headers, payload=None):
    data=None if payload is None else json.dumps(payload).encode()
    req=urllib.request.Request(url,data=data,headers={**headers,'Content-Type':'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=8) as r:
            return json.loads(r.read(262144))
    except Exception:
        raise Problem('Сервис не подтвердил запрос. Проверь настройки и статус перед повтором.') from None


def host(value):
    if (not isinstance(value,str) or len(value)>253 or not re.fullmatch(
          r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',value)):
        raise Problem('Нужно доменное имя латиницей без пути.')
    return value


def dns(config,call=api):
    domain=host(config['domain'])
    ip=ipaddress.IPv4Address(config['ip'])
    zone=config.get('zone','')
    if not ip.is_global or not re.fullmatch('[a-f0-9]{32}',zone) or not config.get('token'):
        raise Problem('Для автоматической настройки нужен Cloudflare и публичный IPv4.')
    headers={'Authorization':'Bearer '+config['token']}
    url='https://api.cloudflare.com/client/v4/zones/'+zone+'/dns_records'
    response=call(url+'?name='+domain,headers)
    if response.get('success') is not True or not isinstance(response.get('result'),list):
        raise Problem('Не удалось проверить домен.')
    existing=[r for r in response['result'] if r['type'] in ('A','AAAA','CNAME')]
    if response.get('result_info',{}).get('total_pages',1)>1:
        raise Problem('Проверь DNS вручную. Записей несколько страниц.')
    if existing:
        if len(existing)==1 and existing[0]['type']=='A' and existing[0]['content']==str(ip) and not existing[0].get('proxied'):
            return 'Адрес уже указан. Изменений нет.'
        raise Problem('Адрес занят. Существующие записи не менялись.')
    result=call(url,headers,dict(type='A',name=domain,content=str(ip),ttl=300,proxied=False))
    if result.get('success') is not True:
        raise Problem('Изменение DNS не подтверждено.')
    return 'Создана A-запись. Дождись обновления DNS и проверь HTTPS.'


class Kassa:
    base='https://api.yookassa.ru/v3/payments'

    def __init__(self,config,call=api):
        shop,key=config.get('shop',''),config.get('key','')
        if not shop.isdigit() or not key.startswith('test_') or len(key)<12:
            raise Problem('Нужны настройки тестового магазина ЮKassa. Боевые ключи запрещены.')
        self.headers={'Authorization':'Basic '+base64.b64encode((shop+':'+key).encode()).decode()}
        self.domain=host(config['domain'])
        self.call=call

    def begin(self,path,name,cap):
        with db(path) as c:
            if not active(c,name)[1]:
                raise Problem('Приём оплат выключен.')
            row=c.execute('SELECT * FROM orders WHERE name=? AND capability=?',(name,cap)).fetchone()
            if not row or not row['amount'] or row['status']!='waiting':
                raise Problem('Не найдена заявка для оплаты.')
            oid=row['id']
        if row['payment']:
            result=self.fetch(row['payment'])
        else:
            body={'amount':{'value':str(row['amount'])+'.00','currency':'RUB'},'capture':True,
                  'confirmation':{'type':'redirect','return_url':'https://'+self.domain+'/'+name+'/'},
                  'metadata':{'order':oid},'description':'Учебная заявка '+oid}
            result=self.call(self.base,{**self.headers,'Idempotence-Key':'starter-'+oid},body)
        pid=result.get('id','')
        url=(result.get('confirmation') or {}).get('confirmation_url','')
        parsed=urlparse(url)
        if (result.get('test') is not True or result.get('status')!='pending'
            or not re.fullmatch('[a-zA-Z0-9-]{8,64}',pid) or parsed.scheme!='https'
            or not (parsed.hostname or '').endswith(('.yookassa.ru','.yoomoney.ru')) and parsed.hostname not in ('yookassa.ru','yoomoney.ru')):
            raise Problem('Тестовая ссылка не получена. Сверь статус в кабинете.')
        with db(path) as c:
            if not active(c,name)[1]:
                raise Problem('Приём оплат остановлен. Сверь созданный платёж.')
            c.execute('UPDATE orders SET payment=? WHERE id=? AND (payment IS NULL OR payment=?)',(pid,oid,pid))
            if order(c,oid)['payment']!=pid:
                raise Problem('Обнаружено расхождение платежей.')
        return url

    def fetch(self,pid):
        if not re.fullmatch('[a-zA-Z0-9-]{8,64}',pid):
            raise Problem('Неизвестный платёж.')
        return self.call(self.base+'/'+pid,self.headers)

    def verify(self,path,pid):
        with db(path) as c:
            row=c.execute('SELECT id FROM orders WHERE payment=?',(pid,)).fetchone()
            if not row:
                return False
        result=self.fetch(pid)
        with db(path) as c:
            return apply_verified(c,row['id'],result)
