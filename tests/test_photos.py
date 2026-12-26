"""Owner-only Telegram fixtures. No network, Codex login or live server."""
import base64
import io
import json
import re
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from tests import test_sites as scenarios

try:
    from PIL import Image
except ImportError:
    Image = None


def sample(fmt="JPEG", color="red"):
    out = io.BytesIO()
    im = Image.new("RGB", (37, 21), color)
    exif = im.getexif()
    exif[270] = "private-location"
    im.save(out, format=fmt, exif=exif.tobytes())
    return out.getvalue()


@unittest.skipUnless(Image, "Install python3-pil for image decoding tests")
class Photos(unittest.TestCase):
    def setUp(self):
        delay=patch('src.telegram.time.sleep')
        delay.start()
        self.addCleanup(delay.stop)
        self.s = s = scenarios.Scenario("test_published_gap")
        s.setUp()
        self.addCleanup(s.doCleanups)
        self.downloads = []
        self.data = {"a":sample(), "b":sample("PNG","blue"), "c":sample("WEBP","green")}
        original = s.tg._request
        def request(method, data):
            if method == 'getFile':
                self.downloads.append(data['file_id'])
                return {'result':{'file_path':data['file_id']}}
            return original(method, data)
        s.tg._request = request
        s.tg._download = lambda fid, path: path.write_bytes(self.data[fid])
        self.ai = s.runtime.codex = Mock()
        self.ai.ask.return_value = "Вижу кадр"

    def push(self, *messages):
        s = self.s
        s.queue = []
        for fields in messages:
            s.seq += 1
            s.queue.append(dict(update_id=s.seq,message={"chat":{"id":42},"from":{"id":42},**fields}))
        n = len(s.messages)
        s.runtime.tick()
        return '\n'.join(s.messages[n:])

    def pic(self, fid='a', **extra):
        return dict(photo=[dict(file_id=fid,width=37,height=21),dict(file_id='tiny',width=2,height=1)], **extra)

    def doc(self, fid='b', name='работа.png', **extra):
        return dict(document=dict(file_id=fid,file_name=name,file_size=150),**extra)

    def test_photo_and_file(self):
        for item, fid in ((self.pic(),'a'),(self.doc(),'b'),(self.doc('c','3.webp'),'c')):
            self.push(item)
            self.assertEqual(self.downloads[-1:], [fid])
        self.assertEqual(len(list((self.s.space/'inbox').iterdir())), 3)

    def test_album_and_stranger(self):
        self.push(self.pic(media_group_id='g',caption='Опиши фотографии'),
                  self.pic('tiny', media_group_id='g', **{'from':{'id':13}}),
                  self.doc(media_group_id='g'))
        self.assertEqual(self.downloads,['a','b'])
        self.ai.ask.assert_called_once()
        self.s.runtime.tick()
        self.assertEqual(self.downloads,['a','b'])

    def test_site_render(self):
        self.s.send('/site new lime')
        self.push(self.pic(media_group_id='g'),self.doc(media_group_id='g'))
        self.s.restart()
        result=self.s.send('/site photos lime cover=1 gallery=2')
        self.assertIn('HTML',result)
        html=self.s.files[-1][1]
        self.assertEqual(html.count(b'data:image/'),2)
        self.assertNotIn(b'private-location',base64.b64decode(html.split(b'base64,')[1].split(b'"')[0]))

    def test_analysis_standalone_html_and_actual_cli_arguments(self):
        from src.codex import CodexRunner
        s = self.s
        (s.space/'AGENTS.md').write_text('Кодер')
        calls=[]
        def run(args,**kwargs):
            calls.append(args)
            self.assertIn('Первую на главный',kwargs['input'])
            paths=[Path(args[i+1]) for i,v in enumerate(args) if v=='--image']
            self.assertEqual(len(paths),2)
            for path, channel in zip(paths,[0,2]):
                self.assertEqual(path.parent,s.space/'inbox')
                with Image.open(path) as im:
                    self.assertGreater(im.getpixel((1,1))[channel],220)
                    self.assertFalse(im.getexif())
            out=s.space/'outbox'
            out.mkdir()
            (out/'lime-v2.html').write_text('<html><img src="[[PHOTO:1]]"><img src="[[PHOTO:2]]"></html>')
            Path(args[args.index('-o')+1]).write_text('Проверь макет\n[[SEND_FILE:outbox/lime-v2.html]]')
            return Mock(returncode=0)
        s.runtime.codex=CodexRunner(s.space,run=run)
        self.push(self.pic(media_group_id='u'),self.doc(media_group_id='u'))
        s.send('Первую на главный экран, остальные в галерею lime-v2.html')
        self.assertEqual(len(calls),1)
        self.assertEqual(s.files[-1][0],'lime-v2.html')
        html=s.files[-1][1]
        self.assertNotIn(b'[[PHOTO',html)
        self.assertEqual(html.count(b'data:image/'),2)
        self.assertNotIn(b'inbox/',html)

    def test_split_album_replay_and_caption_does_not_authorize(self):
        self.push(self.pic(media_group_id='g'))
        self.s.restart()
        self.push(self.doc(media_group_id='g'))
        self.assertEqual(len(self.s.runtime.photos.items()),2)
        self.push(self.pic(caption='/site new stolen'))
        self.assertFalse((self.s.space/'sites/stolen').exists())

    def test_invalid_images_and_paths(self):
        self.data['bad']=b'<svg onload="alert()"/>'
        for item in (self.doc('bad'),self.pic('bad')):
            self.assertIn('Не удалось',self.push(item))
        self.assertEqual(self.s.runtime.photos.items(),[])
        too_big=self.doc()
        too_big['document']['file_size']=21*1024*1024
        self.assertIn('20 МБ',self.push(too_big))
        self.assertNotIn('b',self.downloads)
        self.assertFalse(self.ai.ask.called)
        self.assertIn('десяти',self.push(*[self.pic(media_group_id='x') for _ in range(11)]))
        self.assertNotIn('a',self.downloads)
        self.push(self.pic())
        self.assertEqual(len(self.s.runtime.photos.items()),1)
        self.push(self.doc('bad'))
        self.assertEqual(self.s.runtime.photos.items(),[])

    def test_single_slot_edit_keeps_other_assets_and_rejects_bad_number(self):
        s=self.s
        s.send('/site new lime')
        self.ai.ask.return_value='[[SITE_PHOTOS:lime cover=1 background=2 logo=1 gallery=1,2]]'
        self.push(self.pic(media_group_id='g',caption='В Лайм первую на обложку, вторую на фон'),
                  self.doc(media_group_id='g'))
        old=s.files[-1][1]
        self.assertEqual(old.count(b'data:image/'),5)
        self.push(self.doc('c','new.webp'))
        self.assertIn('HTML',s.send('/site photos lime cover=1'))
        new=s.files[-1][1]
        self.assertNotEqual(old,new)
        self.assertEqual(re.sub(b'class="cover" src="[^"]+"',b'',old),
                         re.sub(b'class="cover" src="[^"]+"',b'',new))
        self.assertIn('Нет такого',s.send('/site photos lime cover=- logo=9'))
        s.send('/site preview lime')
        self.assertEqual(s.files[-1][1],new)
        self.assertIn('HTML',s.send('/site photos lime gallery=-'))
        self.assertEqual(s.files[-1][1].count(b'data:image/'),3)

    def test_transparent_logo_metadata_and_tamper(self):
        logo=io.BytesIO()
        Image.new('RGBA',(5,7),(0,128,64,100)).save(logo,format='PNG')
        self.data['logo']=logo.getvalue()
        self.push(self.doc('logo','../../logo.PNG'))
        path=self.s.runtime.photos.paths()[0]
        self.assertEqual(path.parent,self.s.space/'inbox')
        with Image.open(path) as decoded:
            self.assertEqual(decoded.getpixel((2,2))[3],100)
        path.write_bytes(b'changed')
        self.assertIn('изменился',self.s.send('Что на фото?'))
        self.assertFalse(self.ai.ask.called)

    def test_confirm_version_and_rollback(self):
        from tests.test_sites_full import Flow
        from src.site_web import app
        s=self.s
        f=Flow('test_version_booking_rollback')
        f.setUp()
        self.addCleanup(f.doCleanups)
        host=f.host
        host.state=s.runtime.state_dir
        cfg=dict(f.settings,state=str(host.state.resolve()))
        (f.conf/'host.json').write_text(json.dumps(cfg))
        s.runtime.sites.host=host
        s.send('/site new lime')
        self.push(self.pic())
        s.send('/site photos lime cover=1')
        def ask(op):
            reply=s.send('/site '+op+' lime')
            self.assertNotIn('base64',reply)
            self.assertIn('/site confirm',reply)
            return re.search(r'/site confirm [a-f0-9]+',reply)[0]
        confirm=ask('publish')
        s.send('/site cancel')
        self.assertIn('недействительно',s.send(confirm))
        self.assertNotEqual(f.request('/lime/')[0],200)
        confirm=ask('publish')
        self.assertIn('Установлена версия',s.send(confirm))
        self.assertIn('недействительно',s.send(confirm))
        first=f.request('/lime/')[1]
        self.assertIn('data:image/jpeg',first)
        self.push(self.doc())
        s.send('/site photos lime cover=1')
        self.assertEqual(f.request('/lime/')[1],first)
        s.send(ask('publish'))
        self.assertNotEqual(first,f.request('/lime/')[1])
        s.send(ask('rollback'))
        self.assertEqual(first,f.request('/lime/')[1])
        headers=[]
        app(host.path,'demo.example.org')({'PATH_INFO':'/lime/','REQUEST_METHOD':'GET'},
                                          lambda status,fields:headers.extend(fields))
        self.assertIn('img-src data:',dict(headers)['Content-Security-Policy'])

    def test_ten_photos_fresh_poll_and_duplicate_members(self):
        s=self.s
        s.send('/site new lime')
        group=[self.pic('a' if n%2 else 'b',media_group_id='batch') for n in range(10)]
        get=s.tg._request
        counts=[]
        def partial(method,args):
            payload=get(method,args)
            if method=='getUpdates':
                counts.append(args['offset'])
                if len(counts)==1:
                    return {'result':payload['result'][:3]}
            return payload
        s.tg._request=partial
        self.push(*group)
        self.assertEqual(counts,[2,2])
        self.assertEqual(len(self.downloads),10)
        self.assertIn('HTML',s.send('/site photos lime cover=1 gallery=2,3,4,5,6,7,8,9,10'))
        self.assertEqual(s.files[-1][1].count(b'data:image/'),10)
        self.assertIn('10.',s.send('/photos'))
