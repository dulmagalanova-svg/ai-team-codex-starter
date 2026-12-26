from __future__ import annotations
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, Mock
from urllib.parse import urlencode
import zipfile

from src import bundles, inspection, connections as net, blueprints
from src.studio_app import App
from src.studio import dump
from src.site_store import Problem
from src.telegram import TelegramClient
from tests import test_sites


class StudioTest(unittest.TestCase):
    def setUp(self):
        self.s = s = test_sites.Scenario('test_published_gap')
        s.setUp()
        self.addCleanup(s.doCleanups)
        self.say=s.send
        self.assertIn('lime',self.say('/project lime'))
        self.st=s.runtime.studio
        self.work=self.st.versions.work
        self.links=self.st.root/'connections.json'
        dump(self.links,{'lime':dict(domain='demo.example.org',repo='owner/example',github='fixture')})
        self.assertIn('прошли',self.say('/build landing'))
        self.page=self.work/'public/index.html'

    def ask(self,line):
        answer=self.say(line)
        self.assertIn('/approve ',answer)
        return re.search(r'/approve [a-f0-9]+',answer)[0]

    def test_scoped_memory_preference_history_reboot(self):
        self.say('/prefer тёплые цвета')
        self.say('/remember макет один')
        self.say('первый запрос')
        self.say('/project clay')
        self.assertNotIn('макет один',self.say('/remember'))
        self.assertIn('тёплые',self.say('/prefer'))
        self.assertFalse(self.s.runtime._history())
        self.s.restart()
        self.assertIn('clay',self.say('/project'))
        self.say('/project lime')
        self.assertIn('макет один',self.say('/remember'))
        self.assertEqual(self.s.runtime._history()[0]['text'],'первый запрос')
        self.assertIn('lime',self.say('/projects'))

    def test_export_import_roundtrip(self):
        self.say('/export')
        name,archive=self.s.files[-1]
        self.assertEqual(bundles.unpack(archive),blueprints.create('landing'))
        self.assertNotIn(b'.state',archive)
        self.say('/project paper')
        self.s.tg.download_document=lambda fid,dest:dest.write_bytes(archive)
        self.assertIn('Импорт',self.say('',document={'file_id':'1','file_name':'demo.zip'}))
        self.assertEqual(self.st.versions.content(),archive)
        self.assertIn('пустой',self.say('',document={'file_id':'2','file_name':'demo.zip'}))

    def test_restore_cancel_tamper_restart_replay(self):
        old=self.page.read_bytes()
        self.page.write_bytes(old+b'<!-- version two -->')
        self.say('/save')
        self.assertIn('2 (',self.say('/versions'))
        nonce=self.ask('/restore 1')
        self.say('/cancel')
        self.assertIn('недействительно',self.say(nonce))
        nonce=self.ask('/restore 1')
        self.page.write_bytes(old+b'<!-- changed -->')
        self.assertIn('изменились',self.say(nonce))
        nonce=self.ask('/restore 1')
        self.s.restart()
        self.assertIn('Возвращена',self.say(nonce))
        self.assertEqual(old,self.page.read_bytes())
        self.assertIn('недействительно',self.say(nonce))

    def test_other_sender_forwarded_text_and_caption(self):
        self.assertFalse(self.say('/restore 1',owner=123))
        self.assertFalse(self.say('/update',forward_origin={}))
        self.assertFalse(self.say('/deploy',via_bot={}))
        proof=self.ask('/restore 1')
        self.assertFalse(self.say(proof,forward_origin={}))
        self.say('',document=dict(file_id='bad',file_name='no.exe'),caption=proof)
        self.assertIn('недействительно',self.say(proof))

    def test_auto_snapshot_and_recheck(self):
        class Writer:
            def ask(_,text,history):
                self.page.write_text(blueprints.LANDING)
                return 'Сделано'
        self.s.runtime.codex=Writer()
        self.page.write_text('<a href="missing.html">ссылка</a>')
        self.assertIn('не найден',self.say('/check'))
        self.assertIn('прошли',self.say('/fix'))
        self.assertEqual(len(self.st.versions.history()),3)
        self.assertIn('прошли',self.say('/check'))

    def test_forwarded_media_types(self):
        for kind in ['video','audio','video_note']:
            msg={'chat':{'id':42},'from':{'id':42},kind:{'file_id':'x'}}
            item=self.s.tg.parse_update({'update_id':5,'message':msg})
            self.assertEqual('x',item.document_file_id)
            self.assertTrue(item.document_file_name.endswith(('.mp3','.mp4')))
            msg['from']['id']=37
            self.assertIsNone(self.s.tg.parse_update({'update_id':6,'message':msg}))

    def test_templates(self):
        for t in ('shop','crm','bot','account','course','booking'):
            self.say('/project '+t)
            self.assertIn('отправлены',self.say('/build '+t))
            archive=bundles.unpack(self.s.files[-1][1])
            for name,b in archive.items():
                if name.endswith('.py'):
                    compile(b,name,'exec')
        self.assertIn('пустой',self.say('/build landing'))

    def test_screen_documents(self):
        with patch.object(inspection,'screens',return_value=[(390,b'phone',[]),(1440,b'desktop',[])]) as p:
            before=len(self.s.files)
            result=self.say('/screen')
            self.assertEqual(p.call_count,1)
            self.assertIn('1440',result)
            self.assertIn('390',result)
            self.assertEqual([body for n,body in self.s.files[before:]],[b'phone',b'desktop'])

    def test_health_changes_only(self):
        self.say('/watch on')
        with patch.object(inspection,'fetch',return_value=self.page.read_bytes()) as p:
            self.st.watch()
            count=len(self.s.messages)
            self.st.next_watch=0
            self.st.watch()
            self.assertEqual(len(self.s.messages),count)
            self.assertIn('совпадает',self.say('/health'))
            p.side_effect=OSError()
            self.st.next_watch=0
            self.st.watch()
            self.assertIn('доступности',self.s.messages[-1])
        self.say('/watch off')
        with patch.object(inspection,'fetch') as p:
            self.st.watch()
            p.assert_not_called()

    def test_deploy_rollback_and_config_change(self):
        web=self.s.root/'host'
        sub=web/'lime'
        sub.mkdir(parents=True)
        with patch.object(net,'DEPLOY',web),patch.object(inspection,'fetch',return_value=self.page.read_bytes()) as fetch:
            approval=self.ask('/deploy')
            self.assertFalse((sub/'current').exists())
            self.assertIn('Проверен',self.say(approval))
            previous=net.current(sub)
            self.page.write_bytes(self.page.read_bytes()+b'<!-- new -->')
            self.assertIn('отменено',self.say(self.ask('/deploy')))
            self.assertEqual(net.current(sub),previous)
            self.assertEqual((sub/'current/index.html').read_bytes(),fetch.return_value)
            approval=self.ask('/deploy')
            dump(self.links,{'lime':dict(domain='new.example.org')})
            self.assertIn('изменились',self.say(approval))

    def test_branch_mock_and_recheck(self):
        requests=[]
        def request(url,token='',payload=None):
            requests.append((url,payload))
            if url.endswith('/git/blobs'):
                b=base64.b64decode(payload['content'])
                return {'sha':hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()}
            if url.endswith('/owner/example'):
                return {'full_name':'owner/example','default_branch':'main'}
            if '/git/ref/heads/' in url:
                return {'object':{'sha':'a'*40}}
            return {'sha':'a'*40}
        with patch.object(net,'request',request):
            approval=self.ask('/github')
            self.assertFalse(any(body for url,body in requests))
            self.assertIn('ветка',self.say(approval))
        payload=next(data for url,data in requests if url.endswith('/git/refs'))
        self.assertTrue(payload['ref'].startswith('refs/heads/coder-lime-'))
        self.assertEqual(next(data for url,data in requests if url.endswith('/git/trees'))['tree'][0]['path'],'public/index.html')

    def test_dns_expired(self):
        dump(self.links,{'lime':dict(domain='demo.example.org',ip='192.0.2.1')})
        with patch.object(net,'dns',return_value='Передано') as dns:
            approval=self.ask('/dns')
            with patch('src.studio.time.time',return_value=9e9):
                self.assertIn('недействительно',self.say(approval))
            dns.assert_not_called()
            self.assertIn('Передано',self.say(self.ask('/dns')))
            dns.assert_called_once()

    def test_update_required_owner_and_modified_zip(self):
        sha='b'*40
        blob=io.BytesIO()
        with zipfile.ZipFile(blob,'w') as archive:
            for path in ('src/main.py','start.sh','voice_setup.py','VERSION','src/studio.py','src/connections.py','update_starter.py','tests/test_studio.py'):
                archive.writestr('ai-team-codex-starter-'+sha+'/'+path,'1.1.0' if path=='VERSION' else '# demo')
        def request(url):
            if '/commits/' in url:
                return {'sha':sha}
            if '/contents/' in url:
                return {'content':base64.b64encode(b'1.1.0').decode()}
            return blob.getvalue()
        with patch.object(net,'request',request),patch('update_starter.validate_updated_tree'),patch('src.connections.subprocess.run'),patch('update_starter.apply_archive',return_value=Path('copy')) as apply:
            approval=self.ask('Кодер, проверь, есть ли у тебя обновления, и обновись.')
            apply.assert_not_called()
            self.say('/cancel')
            self.assertIn('недействительно',self.say(approval))
            approval=self.ask('/update')
            next(self.st.root.glob('release-*.zip')).write_bytes(b'changed')
            self.assertIn('не завершено',self.say(approval))
            apply.assert_not_called()
            approval=self.ask('/update')
            self.assertIn('Перезапускаю',self.say(approval))
            apply.assert_called_once()
            self.assertTrue(self.st.restart)

    def test_untrusted_zip_and_invalid_web_reference(self):
        for name in ['../out.txt','app/AGENTS.md','.env','bad.exe','x/y.zip','C:/abs.txt','inbox/.git/config']:
            out=io.BytesIO()
            with zipfile.ZipFile(out,'w') as a:
                a.writestr(name,b'x')
            with self.assertRaises(Problem):
                bundles.unpack(out.getvalue())
        with patch('socket.getaddrinfo',return_value=[(0,0,0,0,('127.0.0.1',443))]),patch('socket.create_connection') as connect:
            with self.assertRaises(Problem):
                inspection.reference('https://internal.example.org/')
            connect.assert_not_called()

    def test_reference_summary(self):
        with patch.object(inspection,'fetch',return_value=blueprints.LANDING.encode()):
            data=json.loads(inspection.reference('https://example.org/'))
            self.assertTrue(data['mobile_viewport'])
            self.assertIn('#7a3423',data['colors'])
            self.assertIn('чашку',str(data['headings_and_links']))

    def test_test_store_rejects_mismatch_and_live(self):
        from src.studio_app import TestCheckout
        with self.assertRaises(ValueError):
            TestCheckout('42','live_fixture_example','https://demo.example.org/')
        shop=TestCheckout('42','test_fixture_example','https://demo.example.org/')
        result=dict(id='payment-demo',test=True,status='pending',amount=dict(value='900.00',currency='RUB'),
                    metadata=dict(order='order1'),confirmation=dict(confirmation_url='https://yookassa.ru/test'))
        shop.call=Mock(return_value=result)
        pid,status,url=shop.check('order1',900,'')
        self.assertIn('Ожидает',status)
        self.assertEqual(shop.call.call_args.kwargs['order'],'order1')
        self.assertEqual(url,'https://yookassa.ru/test')
        for invalid in [dict(test=False),dict(metadata={}),dict(amount={}),dict(id='other-id')]:
            shop.call.return_value={**result,**invalid}
            with self.assertRaises(ValueError):
                shop.check('order1',900,pid)
        shop.call.return_value=dict(result,paid=True,status='succeeded')
        self.assertIn('подтверждена',shop.check('order1',900,pid)[1])

    def test_auto_repair_after_text(self):
        def answer(text,history):
            self.page.write_text(blueprints.LANDING if history or 'Один раз' in text else '<img src="absent.jpg">')
            return 'Макет'
        self.s.runtime.codex=Mock()
        self.s.runtime.codex.ask.side_effect=answer
        response=self.say('Добавь анимацию')
        self.assertIn('Повторная проверка',response)
        self.assertIn('прошли',response)
        self.assertEqual(self.s.runtime.codex.ask.call_count,2)
        self.assertEqual(len(self.st.versions.history()),3)

    def test_local_apps(self):
        from datetime import datetime,timedelta
        dt=(datetime.now()+timedelta(days=5)).strftime('%Y-%m-%dT12:00')
        for mode,label in [('booking',dt),('crm','Клиент 1'),('account','Тест'),
                           ('course',blueprints.LABELS['course']),('shop','Керамика')]:
            from src.studio_app import LESSONS
            if mode=='course':
                label=LESSONS[0]
            key=secrets.token_hex(14)
            app=App(self.s.root/(mode+'.db'),mode,key)
            def call(params,cookie='',path='/'):
                b=urlencode(params).encode()
                env=dict(REQUEST_METHOD='POST' if params else 'GET',HTTP_HOST='localhost:8765',
                         HTTP_COOKIE=cookie,HTTP_ORIGIN='http://localhost:8765',PATH_INFO=path,
                         CONTENT_LENGTH=str(len(b)),**{'wsgi.input':io.BytesIO(b)})
                headers={}
                result=b''.join(app(env,lambda status,h:headers.update(h))).decode()
                return result,headers
            self.assertIn('Пароль',call({})[0])
            html,headers=call(dict(password=key))
            cookie=headers['Set-Cookie'].split(';')[0]
            self.assertIn('Обновите',call(dict(label=label),cookie)[0])
            csrf=re.search(r'name="csrf" value="([^"]+)"',html)[1]
            response=call(dict(label=label,csrf=csrf),cookie)[0]
            self.assertIn('<li>',response)
            if mode=='booking':
                self.assertIn('уже есть',call(dict(label=label,csrf=csrf),cookie)[0])
                self.assertIn('BEGIN:VEVENT',call({},cookie,'/calendar.ics')[0])
            if mode=='crm':
                self.assertIn('Завершён',call(dict(label=label,stage='Завершён',csrf=csrf),cookie)[0])
            if mode=='course':
                self.assertIn('1 из 3',response)
            self.assertEqual(sqlite3.connect(app.path).execute('SELECT count(*) FROM items').fetchone()[0],1)
