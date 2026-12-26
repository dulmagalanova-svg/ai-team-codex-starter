"""The bot has exactly one fixed site host. No shell or user-supplied service names."""
from __future__ import annotations
from pathlib import Path
import json
import subprocess
import time
import secrets
from .site_store import Problem, db, active, publish, previous, backup, digest
from .site_web import CONFIG,ROOT

WEB_MODULE=Path('/opt/coder-sites/src/site_web.py')
from .site_providers import api, dns, host, Kassa

UNITS=['coder-sites.service','coder-sites-https.service']


class Host:
    def __init__(self,state,owner,config=CONFIG,root=ROOT):
        self.config=config
        self.state=state
        self.root=root
        self.owner=owner
        self.path=root/'sites.db'
        self.domain=None

    def load(self):
        if not (self.config/'host.json').is_file():
            raise Problem('Сервер не настроен. Сначала пройди однократную настройку site_setup.py.')
        data=json.loads((self.config/'host.json').read_text())
        if data['state']!=str(self.state.resolve()) or data['owner']!=self.owner:
            raise Problem('Эта установка не привязана к серверу сайта.')
        self.domain=host(data['domain'])
        return data

    def unit(self,*args):
        return subprocess.run(['/usr/bin/systemctl',*args],capture_output=True,timeout=45,check=True)

    def running(self):
        for unit in UNITS:
            self.unit('is-active','--quiet',unit)

    def info(self):
        self.load()
        try:
            self.running()
            return self.domain+' · Обе службы активны. Проверка сайта — /site verify lime'
        except (OSError,subprocess.SubprocessError):
            return self.domain+' · Службы не подтверждены. Проверь /site server.'

    def snapshot(self):
        if not self.path.is_file():
            raise Problem('База сайта отсутствует. Проверь настройку.')
        bucket=self.state/'site-backups'
        bucket.mkdir(mode=0o700,exist_ok=True)
        dst=bucket/(str(time.time_ns())+'.db')
        n=backup(self.path,dst)
        dst.chmod(0o600)
        return 'Копия '+dst.name+' проверена. Заявок — '+str(n)+'.'

    def plan(self,op,name,spec=None):
        data=self.load()
        if op=='dns':
            if not data.get('zone') or not data.get('token'):
                raise Problem('Автоматический DNS не настроен. Укажи A-запись в кабинете своего провайдера.')
            return 'Добавить отсутствующую A-запись '+self.domain+' → '+data['ip']+' в зоне '+data['zone'][-6:]
        if op=='server':
            return 'Запустить две службы сайта и автоматический HTTPS для '+self.domain
        self.running()
        url='https://'+self.domain+'/'+name+'/'
        with db(self.path) as c:
            current=c.execute('SELECT version,pay FROM sites WHERE name=?',(name,)).fetchone()
            version=str(tuple(current)) if current else 'первая версия'
            if op=='publish':
                if spec.get('photos') and self.config==CONFIG and (
                        not WEB_MODULE.is_file() or 'img-src data:' not in WEB_MODULE.read_text()):
                    raise Problem('Сначала обнови веб-службу Coder Sites до версии с фото. Черновик доступен через /site preview '+name)
                msg='Открыть доступ к учебному сайту '+url+' · '+digest(spec)
            elif op=='rollback':
                msg='Вернуть предыдущую страницу '+url+' · '+digest(previous(c,name))
            elif op in ('on','off'):
                live,_,_=active(c,name)
                if op=='on':
                    if not live['deposit']:
                        raise Problem('В этом проекте нет предоплаты.')
                    web=json.loads((self.config/'web.json').read_text())
                    Kassa(web)
                    msg='Включить тестовые платежи '+url+' · магазин '+web['shop']+' · '+str(live['deposit'])+' ₽'
                else:
                    msg='Остановить новые тестовые платежи '+url+'. Ранее созданные ссылки не отменяются.'
            elif op=='hide':
                active(c,name)
                msg='Закрыть доступ к странице '+url+' без удаления заявок'
            else:
                raise Problem('Неизвестное действие.')
        return msg+' · Исходное состояние '+version

    def execute(self,op,name,spec):
        config=self.load()
        if op=='dns':
            return dns(config)
        if op=='server':
            self.unit('enable','--now',*UNITS)
            self.running()
            return 'Службы запущены. HTTPS проверяется после публикации командой /site verify lime.'
        note=self.snapshot()
        with db(self.path) as c:
            if op in ('publish','rollback'):
                v=publish(c,name,spec if op=='publish' else previous(c,name))
                result=f'Установлена версия {v} · https://{self.domain}/{name}/\nПроверь доступность через /site verify {name}'
            elif op=='hide':
                c.execute('UPDATE sites SET pay=0,hidden=1 WHERE name=?',(name,))
                result='Страница скрыта. Новые платежи остановлены.'
            elif op in ('on','off'):
                c.execute('UPDATE sites SET pay=? WHERE name=?',(int(op=='on'),name))
                result=('Тестовые платежи включены. Проверь магазин.' if op=='on' else
                        'Новые платежи выключены. Существующие платежи сверяются отдельно.')
            else:
                raise Problem('Неизвестное действие.')
        return note+'\n'+result

    def view(self,op,name):
        self.load()
        if op=='backup':
            return self.snapshot()
        with db(self.path) as c:
            spec,pay,num=active(c,name)
            rows=c.execute('SELECT id,slot,status FROM orders WHERE name=? ORDER BY rowid DESC LIMIT 20',(name,)).fetchall()
        if op=='orders':
            return 'Последние учебные заявки\n'+('\n'.join(
                f"{r['id']} · {r['slot']} · "+('Подтверждена' if r['status']=='confirmed' else 'Ждёт предоплаты')
                for r in rows) or 'Заявок пока нет.')
        url=f'https://{self.domain}/{name}/'
        reply=api(url+'version',{})
        if reply.get('sha')!=digest(spec) or reply.get('version')!=num:
            raise Problem('Версия по HTTPS не совпала. Проверь адрес и состояние служб.')
        return f'HTTPS и версия {num} подтверждены · {url} · тестовые платежи '+('включены' if pay else 'выключены')
