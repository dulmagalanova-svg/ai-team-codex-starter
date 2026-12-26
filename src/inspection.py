"""Static audit, transport for public text, and a separate screenshot worker."""
from __future__ import annotations
import base64
import http.client
from html.parser import HTMLParser
import ipaddress
import json
import os
from pathlib import Path
import posixpath
import re
import socket
import ssl
import subprocess
import sys
from urllib.parse import urlsplit,unquote,urljoin
from .site_store import Problem
from .site_providers import host

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs=[]
        self.ids=set()
        self.missing_alt=0
        self.summary=[]
        self.focus=''
        self.viewport=False

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ('title','h1','h2','button','a'):
            self.focus=tag
        if tag=='meta' and a.get('name')=='viewport' and 'device-width' in (a.get('content') or ''):
            self.viewport=True
        if a.get('id'):
            self.ids.add(a['id'])
        if tag=='img' and 'alt' not in a:
            self.missing_alt+=1
        for key in ('href','src','poster'):
            if key in a:
                self.refs.append(a[key] or '')

    def handle_endtag(self,tag):
        if tag==self.focus:
            self.focus=''

    def handle_data(self,value):
        if self.focus and value.strip() and len(self.summary)<60:
            self.summary.append((self.focus,' '.join(value.split())[:180]))


def audit(files):
    problems=[]
    if 'index.html' not in files:
        problems.append('Нет index.html')
    for name,data in files.items():
        if not name.lower().endswith(('.htm','.html')):
            continue
        tree=Page()
        text=data.decode('utf-8')
        tree.feed(text)
        if not tree.viewport:
            problems.append(name+' · нет viewport для телефона')
        if tree.missing_alt:
            problems.append(name+' · фото без alt '+str(tree.missing_alt))
        if '[[PHOTO:' in text:
            problems.append(name+' · остался маркер фото')
        for ref in tree.refs:
            if not ref or ref=='#':
                problems.append(name+' · пустая ссылка')
            elif ref.startswith('#'):
                if unquote(ref[1:]) not in tree.ids:
                    problems.append(name+' · нет секции '+ref[:60])
            elif ref.lower().startswith(('file:','javascript:')):
                problems.append(name+' · недопустимая ссылка')
            elif not ref.startswith(('data:','//')) and not urlsplit(ref).scheme:
                path=unquote(urlsplit(ref).path)
                if not path:
                    continue
                target=posixpath.normpath(posixpath.join(posixpath.dirname(name),path)).lstrip('/')
                if path.endswith('/'):
                    target=posixpath.join(target,'index.html')
                if target not in files:
                    problems.append(name+' · файл не найден '+target[:80])
    return list(dict.fromkeys(problems))[:20]


def fetch(url,redirects=2):
    if len(url)>1800 or any(ord(ch)<33 for ch in url):
        raise Problem('Укажи открытую HTTPS-страницу.')
    u=urlsplit(url)
    if u.scheme!='https' or u.username or u.password or u.port not in (443,None):
        raise Problem('Только публичные страницы HTTPS без авторизации.')
    domain=host(u.hostname or '')
    # Pin a public IPv4 for this request, keep certificate and Host verification by name.
    ips=[ipaddress.IPv4Address(s[4][0]) for s in socket.getaddrinfo(domain,443,socket.AF_INET,socket.SOCK_STREAM)]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise Problem('Для разбора нужен публичный адрес.')
    conn=http.client.HTTPSConnection(domain,timeout=8)
    try:
        raw=socket.create_connection((str(ips[0]),443),timeout=8)
        conn.sock=ssl.create_default_context().wrap_socket(raw,server_hostname=domain)
        conn.request('GET',(u.path or '/')+('?'+u.query if u.query else ''),
                     headers={'User-Agent':'Coder-Studio/1.0','Accept':'text/html'})
        response=conn.getresponse()
        if response.status in (301,302,303,307,308) and redirects and response.getheader('Location'):
            return fetch(urljoin(url,response.getheader('Location')),redirects-1)
        if response.status!=200 or response.headers.get_content_type()!='text/html':
            raise Problem('Страница не отдала HTML с кодом 200.')
        data=response.read(2_000_001)
        if len(data)>2_000_000:
            raise Problem('HTML больше 2 МБ.')
        return data
    finally:
        conn.close()


def reference(url):
    html=fetch(url).decode('utf-8','replace')
    page=Page()
    page.feed(html)
    colors=list(dict.fromkeys(re.findall(r'#[A-Fa-f0-9]{6}\b',html)))[:8]
    return json.dumps(dict(headings_and_links=page.summary,colors=colors,
                           mobile_viewport=page.viewport,missing_alt=page.missing_alt),
                      ensure_ascii=False)[:6200]


def screens(files):
    if 'index.html' not in files:
        raise Problem('Нужен public/index.html.')
    executable=sys.executable
    args={}
    if hasattr(os,'geteuid') and os.geteuid()==0:
        import pwd
        try:
            account=pwd.getpwnam('coder-preview')
        except KeyError:
            raise Problem('Сначала настрой отдельного пользователя coder-preview по инструкции STUDIO.md.')
        if not account.pw_uid:
            raise Problem('Для браузера нужен непривилегированный пользователь.')
        executable='/opt/coder-preview/bin/python'
        args=dict(user=account.pw_uid,group=account.pw_gid,extra_groups=[])
        home=account.pw_dir
    else:
        home=str(Path.home())
    if sys.platform.startswith('linux') and not any(
            p.is_file() and os.access(p,os.X_OK)
            for p in (Path(home)/'.cache/ms-playwright').glob('chromium*/**/*')
            if p.name in ('chrome','headless_shell','chrome-headless-shell')):
        raise Problem('Браузер Chromium пока не установлен для пользователя просмотра. См. STUDIO.md.')
    try:
        payload=json.dumps({n:base64.b64encode(b).decode() for n,b in files.items()})
        worker=Path(__file__).with_name('screen_worker.py').read_text(encoding='utf-8')
        p=subprocess.run([executable,'-I','-c',worker],input=payload,cwd='/tmp',text=True,
                         env={'HOME':home,'PATH':os.defpath,'LANG':'C.UTF-8'},
                         capture_output=True,timeout=55,check=True,**args)
        results=json.loads(p.stdout)
        if [item[0] for item in results]!=[390,1440]:
            raise ValueError()
        return [(width,base64.b64decode(image,validate=True),issues) for width,image,issues in results]
    except (OSError,ValueError,subprocess.SubprocessError):
        raise Problem('Браузер не завершил проверку. Проверь Playwright, Chromium и песочницу по STUDIO.md.')
