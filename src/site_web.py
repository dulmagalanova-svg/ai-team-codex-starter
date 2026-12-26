"""A small WSGI booking app for the isolated student host."""
from __future__ import annotations
from html import escape
import json
from pathlib import Path
import re
from .site_store import db, active, reserve, digest, Problem, NAME, checked
from .site_providers import Kassa

ROOT=Path('/var/lib/coder-sites')
CONFIG=Path('/etc/coder-sites')
SCRIPT="""
const form=document.querySelector('form'), out=document.querySelector('output');
const pay=document.querySelector('#pay'), check=document.querySelector('#check');
const preview=location.protocol==='file:' || document.body.dataset.offline==='yes';
const slot=()=>form.elements.slot.value;
const key='lesson-'+location.pathname;
let cap=null;
function code(){
  if(!cap)cap=localStorage.getItem(key);
  if(!cap){cap=crypto.randomUUID().replaceAll('-','');localStorage.setItem(key,cap)}
  return cap
}
async function request(action){
 const r=await fetch(action,{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({cap:code(),slot:slot(),client:form.elements.client.value})});
 const data=await r.json(); if(!r.ok)throw Error(data.error||'Проверь подключение');
 return data
}
async function send(action){
 try{
   const data=await request(action);
   if(data.url){location.assign(data.url);return}
   out.textContent='№ '+data.id+' · '+data.slot+' · '+data.status;
   pay.hidden=!data.pay; check.hidden=false;
 }catch(e){out.textContent=e.message}
}
form.onchange=()=>{out.textContent=slot()?'Выбрано '+slot():'Выбери время'};
form.onsubmit=e=>{
 e.preventDefault();
 if(!slot()){out.textContent='Сначала выбери время';return}
 if(preview){out.textContent='Демо. Заявка не отправлена. Выбрано '+slot();return}
 send('book')
};
pay.onclick=()=>send('pay');check.onclick=()=>send('status');
if(!preview){
 try{if(localStorage.getItem(key))send('status')}catch(e){out.textContent='Разреши локальное хранилище для учебной записи.'}
}
"""


def page(spec,preview=False):
    assets=checked(spec).get('photos',{})
    def images(slot,alt):
        return ''.join(f'<img class="{slot}" src="{uri}" alt="{alt}" loading="lazy">'
                       for uri in assets.get(slot,[]))
    background=''
    if 'background' in assets:
        background=('header{background:linear-gradient(#0007,#000b),url("'+
                    assets['background'][0]+'") center/cover}')
    gallery=images('gallery','Пример работы')
    if gallery:
        gallery='<section aria-label="Галерея">'+gallery+'</section>'
    s={k:escape(v) if isinstance(v,str) else v for k,v in spec.items()}
    options=''.join(f'<option>{t}</option>' for t in s['times'])
    money=(f"{s['price']:,} ₽ · Предоплата {s['deposit']:,} ₽ · Остаток {s['price']-s['deposit']:,} ₽".replace(',',' ')
           if s['price'] else 'Без предоплаты')
    note='Демо. Заявка не отправлена.' if preview else 'Учебная запись · Только вымышленные коды · Один участник на браузер'
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{s['title']}</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#f6f3eb;color:#17221e;font:18px/1.5 system-ui;overflow-wrap:anywhere}}
main{{margin:5vh auto;width:min(92%,700px)}}header,form{{padding:clamp(20px,5vw,46px);border-radius:24px}}
header{{color:white;background:{s['color']}}}form{{margin-top:16px;background:white}}
h1{{font:normal clamp(36px,6vw,58px)/1.08 Georgia;margin:25px 0}}
button,select,input{{width:100%;padding:14px;border:1px solid #b0bcb2;border-radius:12px;font:inherit;margin:7px 0 17px}}
button{{background:{s['color']};color:white;cursor:pointer}}output{{display:block;font-weight:bold;margin:10px 0}}
small{{display:block;margin:10px 0}}
img{{display:block;max-width:100%}}.logo{{max-height:72px;margin-bottom:20px}}
.cover{{width:100%;margin-top:22px;border-radius:14px;max-height:500px;object-fit:cover}}
section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr));gap:10px;margin-top:16px}}
.gallery{{width:100%;aspect-ratio:1;object-fit:cover;border-radius:14px}}
{background}</style></head>
<body data-offline="{'yes' if preview else 'no'}"><main>
<small>{note}</small><header>{images('logo','Логотип')}{s['brand']} · {s['day']}<h1>{s['title']}</h1>{s['intro']}{images('cover','Обложка')}</header>{gallery}
<form><b>{money}</b><p>Мест на одно время — {s['seats']}</p><label>Выбрать время<select name="slot">
<option value="">Выбери время</option>{options}</select></label>
<label>Учебный код, например TEST-A<input name="client" maxlength="15" value="TEST-A" autocomplete="off"></label>
<button>Продолжить</button><output aria-live="polite"></output>
<button type="button" id="pay" hidden>Тестовая оплата</button>
<button type="button" id="check" hidden>Проверить статус</button></form></main>
<script>{SCRIPT}</script></body></html>"""


def app(path,domain,kassa=None):
    def wsgi(env,start):
        def reply(code,obj,html=False):
            body=(obj if html else json.dumps(obj,ensure_ascii=False)).encode()
            typ='text/html' if html else 'application/json'
            start(code,[('Content-Type',typ+'; charset=utf-8'),('Cache-Control','no-store'),
                        ('Content-Length',str(len(body))),('X-Content-Type-Options','nosniff'),
                        ('Content-Security-Policy',"default-src 'none'; img-src data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")])
            return [body]
        route=env['PATH_INFO']
        match=re.fullmatch('/('+NAME+')/(book|status|pay|version)?',route)
        method=env['REQUEST_METHOD']
        try:
            if not match and route!='/payment-event':
                return reply('404 Not Found',{})
            if method=='GET' and match and match[2] in (None,'version'):
                with db(path) as c:
                    spec,pay,version=active(c,match[1])
                if match[2]:
                    return reply('200 OK',dict(version=version,sha=digest(spec)))
                return reply('200 OK',page(spec),True)
            if method!='POST' or not env.get('CONTENT_TYPE','').lower().startswith('application/json'):
                return reply('405 Method Not Allowed',{})
            size=int(env.get('CONTENT_LENGTH') or 0)
            if not 0<size<=16384:
                return reply('400 Bad Request',{})
            data=json.loads(env['wsgi.input'].read(size))
            if route=='/payment-event':
                if kassa and data.get('event')=='payment.succeeded':
                    kassa.verify(path,data['object']['id'])
                return reply('200 OK',{})
            if env.get('HTTP_ORIGIN')!='https://'+domain:
                return reply('403 Forbidden',{})
            name,action=match.groups()
            cap=data['cap']
            if action=='pay' and kassa:
                return reply('200 OK',dict(url=kassa.begin(path,name,cap)))
            with db(path) as c:
                spec,enabled,_=active(c,name)
                if action=='book':
                    row=reserve(c,name,data['slot'],data['client'],cap)
                elif action=='status':
                    row=c.execute('SELECT * FROM orders WHERE name=? AND capability=?',(name,cap)).fetchone()
                    if not row:
                        return reply('404 Not Found',{'error':'Заявка не найдена. Выбери время.'})
                else:
                    return reply('404 Not Found',{})
            if action=='status' and kassa and row['payment'] and row['status']=='waiting':
                if kassa.verify(path,row['payment']):
                    with db(path) as c:
                        row=c.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone()
            waiting=row['status']=='waiting'
            return reply('200 OK',dict(id=row['id'],slot=row['slot'],
                         status='Ждёт предоплаты' if waiting else 'Подтверждена',
                         pay=bool(enabled and waiting and kassa)))
        except Problem as ex:
            return reply('503 Service Unavailable' if route=='/payment-event' else '409 Conflict',{'error':str(ex)})
        except (ValueError,TypeError,KeyError,AttributeError):
            return reply('400 Bad Request',{})
        except Exception:
            return reply('503 Service Unavailable',{'error':'Проверка временно недоступна.'})
    return wsgi


def create_app():
    config=json.loads((CONFIG/'web.json').read_text())
    return app(ROOT/'sites.db',config['domain'],Kassa(config) if config.get('shop') else None)
