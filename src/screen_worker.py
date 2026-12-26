"""Isolated subprocess. Only project files supplied on stdin are served."""
import base64
import json
import mimetypes
import sys
from urllib.parse import unquote,urlsplit

def capture(browser,files):
    results=[]
    for width,height in [(390,844),(1440,960)]:
        context=browser.new_context(viewport={'width':width,'height':height},
                                    service_workers='block',accept_downloads=False,
                                    java_script_enabled=False)
        try:
            def route(r):
                u=urlsplit(r.request.url)
                key=unquote(u.path[1:]) or 'index.html'
                if u.scheme!='https' or u.netloc!='preview.invalid' or key not in files:
                    return r.abort()
                return r.fulfill(body=files[key],content_type=mimetypes.guess_type(key)[0] or 'application/octet-stream',
                    headers={'Content-Security-Policy':"default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; base-uri 'none'; form-action 'none'"})
            context.route('**/*',route)
            page=context.new_page()
            page.set_default_timeout(10000)
            page.goto('https://preview.invalid/index.html',wait_until='load')
            issues=page.evaluate("""() => {
              const out=[];
              if(document.documentElement.scrollWidth>innerWidth+1)out.push("Горизонтальная прокрутка");
              for(const i of document.images){i.loading="eager"}
              if([...document.querySelectorAll("button,a")].some(n=>n.getBoundingClientRect().right>innerWidth+1))
                 out.push("Кнопка выходит за край");
              return out;
            }""")
            page.wait_for_timeout(300)
            if page.evaluate('() => [...document.images].some(i=>!i.naturalWidth)'):
                issues.append('Есть незагруженные изображения')
            png=page.screenshot(type='png',animations='disabled')
            results.append([width,base64.b64encode(png).decode(),issues])
        finally:
            context.close()
    return results

if __name__=='__main__':
    from playwright.sync_api import sync_playwright
    files={k:base64.b64decode(v) for k,v in json.load(sys.stdin).items()}
    with sync_playwright() as pw:
        browser=pw.chromium.launch(chromium_sandbox=True,headless=True)
        try:
            print(json.dumps(capture(browser,files)))
        finally:
            browser.close()
