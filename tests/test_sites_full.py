from __future__ import annotations
import io
import json
import re
from unittest.mock import patch
from tests import test_sites as scenarios
from src.site_ops import Host
from src.site_providers import Kassa, dns
from src.site_store import db, Problem, active
from src.site_web import app
from src.telegram import Update
from site_setup import render


class Flow(scenarios.Scenario):
    def setUp(self):
        super().setUp()
        self.conf=self.root/'conf'
        self.conf.mkdir()
        self.host=Host(self.runtime.state_dir,42,self.conf,self.root)
        self.settings=dict(domain='demo.example.org',owner=42,state=str(self.runtime.state_dir.resolve()),
                           zone='b'*32,token='fixture',ip='192.0.2.1')
        self.webcfg=dict(domain=self.settings['domain'],shop='999',key='test_fixture_only')
        (self.conf/'host.json').write_text(json.dumps(self.settings))
        (self.conf/'web.json').write_text(json.dumps(self.webcfg))
        self.runtime.sites.host=self.host
        self.unit_calls=[]
        self.host.unit=lambda *args:self.unit_calls.append(args)
        with db(self.host.path):
            pass
        self.sent=[]
        self.success=False
        self.kassa=Kassa(self.webcfg,self.provider)
        self.web=app(self.host.path,self.settings['domain'],self.kassa)
        self.cap='c'*32

    def provider(self,url,headers,payload=None):
        self.sent.append((url,payload))
        if payload is not None:
            self.purchase=payload
            self.assertEqual('500.00',payload['amount']['value'])
            self.assertIn('Idempotence-Key',headers)
            return dict(id='test-0001',test=True,status='pending',
                        confirmation=dict(confirmation_url='https://yoomoney.ru/test'))
        return dict(id='test-0001',test=True,status='succeeded' if self.success else 'pending',
                    paid=self.success,amount=self.purchase['amount'],metadata=self.purchase['metadata'])

    def request(self,route,params=None):
        body=json.dumps(params).encode()
        env={'PATH_INFO':route,'REQUEST_METHOD':'GET' if params is None else 'POST',
             'CONTENT_LENGTH':str(len(body)),'CONTENT_TYPE':'application/json',
             'HTTP_ORIGIN':'https://demo.example.org','wsgi.input':io.BytesIO(body)}
        status=[]
        result=b''.join(self.web(env,lambda code,headers:status.append(int(code[:3]))))
        return status[0],result.decode()

    def ask(self,line):
        answer=self.send(line)
        self.assertIn('/site confirm',answer)
        return re.search(r'/site confirm [a-f0-9]+',answer)[0]

    def approve(self,line):
        return self.send(self.ask(line))

    def publish(self):
        self.send('/site new lime')
        self.assertIn('Установлена версия',self.approve('/site publish lime'))

    def test_owner_only_direct_and_replay(self):
        self.assertEqual('',self.send('/site new lime',owner=15))
        self.assertEqual('',self.send('/site new lime',forward_origin={}))
        self.assertFalse((self.space/'sites/lime').exists())
        self.send('/site new lime')
        confirmation=self.ask('/site publish lime')
        self.send('/site cancel')
        self.assertIn('недействительно',self.send(confirmation))
        cid=self.ask('/site publish lime')
        self.send('Что дальше?')
        self.assertIn('недействительно',self.send(cid))
        cid=self.ask('/site publish lime')
        self.assertIn('Установлена',self.send(cid))
        count=len(self.messages)
        self.runtime.tick()
        self.assertEqual(count,len(self.messages))
        self.assertIn('недействительно',self.send(cid))

    def test_changed_draft_expired_and_fake_voice(self):
        self.send('/site new lime')
        code=self.ask('/site publish lime')
        spec=self.space/'sites/lime/site.json'
        spec.write_text(spec.read_text().replace('Ани','Аси'))
        self.assertIn('изменилась',self.send(code))
        code=self.ask('/site publish lime')
        with patch('src.site_commands.time.time',return_value=10**11):
            self.assertIn('недействительно',self.send(code))
        code=self.ask('/site publish lime')
        self.assertFalse(self.runtime.sites.route(Update(80,42,code,voice_file_id='v')))
        self.assertIn('недействительно',self.send(code))
        self.assertIn('не распознана',self.send('/site publish ../lime'))
        self.assertIn('не распознана',self.send('/site publsh lime'))
        self.assertIn('не распознана',self.send('/site dns fake'))

    def test_local(self):
        self.send('/site new lime')
        self.assertIn('уже существует',self.send('/site new lime'))
        self.assertIn('HTML',self.send('/site title lime Новый заголовок'))
        self.assertIn('Новый заголовок',self.files[-1][1].decode())
        self.assertIn('HTML',self.send('/site set lime {"intro":"<script>test</script>"}'))
        self.assertNotIn('<script>test</script>',self.files[-1][1].decode())
        self.assertIn('Проверь',self.send('/site set lime {"price":100}'))
        self.assertIn('прошла одна',self.send('/site test lime'))
        self.assertIn('Повтор · подтверждений 1',self.send('/site paytest lime'))
        self.send('/site new clay')
        self.assertIn('6 из 6',self.send('/site test clay'))
        self.assertIn('без предоплаты',self.send('/site paytest clay'))
        self.assertIn('HTML',self.send('/site preview clay'))

    def test_local_symlinks(self):
        folder=self.space/'sites'
        folder.mkdir()
        (folder/'lime').symlink_to(self.conf,target_is_directory=True)
        self.assertIn('ссылкой',self.send('/site new lime'))
        self.assertFalse((self.conf/'site.json').exists())

    def test_version_booking_rollback(self):
        self.publish()
        self.assertEqual(200,self.request('/lime/')[0])
        self.assertEqual(404,self.request('/orders')[0])
        self.assertEqual(404,self.request('/sites.db')[0])
        form=dict(slot='11:00',client='TEST-A',cap=self.cap)
        self.assertEqual(409,self.request('/lime/book',dict(form,slot=''))[0])
        a=self.request('/lime/book',form)
        self.assertEqual(200,a[0])
        self.assertEqual(a,self.request('/lime/book',form))
        self.assertEqual(409,self.request('/lime/book',dict(form,client='TEST-B',cap='d'*32))[0])
        self.assertEqual(404,self.request('/lime/status',dict(cap='e'*32))[0])
        self.assertIn(json.loads(a[1])['id'],self.send('/site orders lime'))
        self.send('/site title lime Версия 2')
        self.approve('/site publish lime')
        self.assertIn('Версия 2',self.request('/lime/')[1])
        self.assertIn('Заявок — 1',self.approve('/site rollback lime'))
        self.assertIn('Маникюр',self.request('/lime/')[1])
        self.assertIn('проверена',self.send('/site backup'))
        self.send('/site set lime {"seats":3}')
        self.assertIn('Есть заявки',self.approve('/site publish lime'))
        with patch('src.site_ops.api',return_value=json.loads(self.request('/lime/version')[1])):
            self.assertIn('подтверждены',self.send('/site verify lime'))
        self.assertIn('скрыта',self.approve('/site hide lime'))
        self.assertNotEqual(200,self.request('/lime/')[0])

    def test_kassa(self):
        self.publish()
        with self.assertRaises(Problem):
            Kassa(dict(self.webcfg,key='live_disabled'))
        form=dict(slot='11:00',client='TEST-A',cap=self.cap)
        self.request('/lime/book',form)
        self.assertEqual(409,self.request('/lime/pay',form)[0])
        self.assertIn('включены',self.approve('/site on lime'))
        self.assertEqual(200,self.request('/lime/pay',form)[0])
        event={'event':'payment.succeeded','object':{'id':'test-0001','paid':True}}
        self.request('/payment-event',event)
        self.assertIn('Ждёт',self.send('/site orders lime'))
        self.assertIn('выключены',self.approve('/site off lime'))
        self.assertEqual(409,self.request('/lime/pay',form)[0])
        self.success=True
        for _ in range(2):
            self.assertEqual(200,self.request('/payment-event',event)[0])
        self.assertIn('Подтверждена',self.send('/site orders lime'))
        with db(self.host.path) as c:
            self.assertEqual(1,c.execute('SELECT count(*) FROM confirmations').fetchone()[0])

    def test_server_and_dns(self):
        self.assertIn('запущены',self.approve('/site server'))
        self.assertEqual(('enable','--now'),self.unit_calls[0][:2])
        with patch('src.site_ops.dns',return_value='OK') as f:
            self.assertEqual('OK',self.approve('/site dns'))
            f.assert_called_once()
        calls=[]
        def fake(url,h,data=None):
            calls.append(data)
            return dict(success=True,result=[])
        self.settings['ip']='1.1.1.1'
        self.assertIn('Создана',dns(self.settings,fake))
        self.assertEqual('demo.example.org',calls[-1]['name'])
        with self.assertRaises(Problem):
            dns(self.settings,lambda u,h:dict(success=True,result=[dict(type='CNAME')]))
        with self.assertRaises(Problem):
            render('invalid host')
        self.assertIn('127.0.0.1:18419',render('demo.example.org')[0])
