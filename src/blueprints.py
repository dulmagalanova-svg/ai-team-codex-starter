from pathlib import Path
import json
from .site_store import Problem
from .studio_app import LABELS

BOT = '''"""Private assistant demo. Configure your OWN separate Telegram bot."""
from local.telegram import TelegramClient
from getpass import getpass
import time

def answer(text):
    if text in ("/start","/help"):
        return "Здравствуйте! Напишите /hours для расписания или /price для стоимости."
    if text=="/hours":
        return "Суббота с 11 до 16 часов."
    if text=="/price":
        return "Пробное занятие стоит 900 ₽."
    return "Пока знаю команды /hours и /price."

if __name__=="__main__":
    owner=int(input("Ваш Telegram ID: "))
    bot=TelegramClient(getpass("Токен нового учебного бота: "),owner)
    offset=0
    while True:
        try:
            for u in bot.poll(offset):
                bot.send(answer(u.text))
                offset=u.update_id+1
            offset=max(offset,bot.next_offset)
        except Exception:
            time.sleep(5)
'''

LANDING = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Тихая мастерская · Керамика</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#422c28;background:#faf3e9;font:18px/1.5 system-ui}
main{width:min(1100px,91vw);margin:auto}header{display:flex;justify-content:space-between;border-bottom:1px solid #b39884;padding:25px 0}
article{display:grid;grid-template-columns:1.2fr 1fr;gap:6%;align-items:center;margin:8vh 0}
h1,h2{font:normal clamp(40px,6.3vw,86px)/1.01 Georgia;margin:.4em 0;letter-spacing:-.04em}
h2{font-size:clamp(28px,4vw,48px)}
a{display:inline-block;background:#7a3423;color:#fff;padding:14px 22px;border-radius:32px;text-decoration:none}
figure{margin:0;aspect-ratio:4/5;border-radius:50% 50% 10px 10px;display:grid;place-items:center;background:radial-gradient(at 20% 5%,#f2cfac,#b75e43)}
.pot{width:63%;aspect-ratio:1.2;border-radius:26% 26% 48% 48%;background:linear-gradient(110deg,#b16844,#f4c597 30%,#bb6744 65%,#733527);box-shadow:0 40px 38px -20px #57231388;animation:appear .8s ease-out}
.pot:before{display:block;content:'';margin:-5% 7%;height:13%;border:5px solid #ebae7f;background:#6c3522;border-radius:50%}
section{padding:24px 0 64px;border-top:1px solid #b39884}
@keyframes appear{from{transform:translateY(16px);opacity:0}}
@media(prefers-reduced-motion:reduce){.pot{animation:none}}
@media(max-width:680px){article{grid-template-columns:1fr;gap:32px;margin:32px 0}figure{aspect-ratio:1.2}header{font-size:14px}}
</style></head>
<body><main><header><b>Тихая мастерская</b><span>Керамика</span></header>
<article><div><span>Суббота · 12:00</span><h1>Слепи чашку своими руками</h1>
<p>За два часа подготовим глину, придадим ей форму и выберем цвет глазури.</p>
<a href="#details">Как проходит занятие</a></div>
<figure role="img" aria-label="Глиняная чаша"><div class="pot"></div></figure></article>
<section id="details"><h2>Первый раз за кругом?</h2><p>Мастер покажет каждый шаг. В группе шесть мест. Глина и обжиг входят в стоимость.</p>
<strong>1 200 ₽ · 2 часа</strong></section></main></body></html>"""


def create(kind):
    here=Path(__file__).parent
    if kind=='landing':
        return {'public/index.html':LANDING.encode()}
    if kind=='bot':
        return {'app/bot.py':BOT.encode(),'app/local/__init__.py':b'',
                'app/local/telegram.py':(here/'telegram.py').read_bytes(),
                'app/local/album.py':(here/'album.py').read_bytes(),
                'app/README.md':'Запусти python3 app/bot.py. Используй отдельного бота. Ответы видит только владелец.'.encode()}
    if kind not in LABELS:
        raise Problem('Выбери landing, bot, shop, account, course, crm или booking.')
    payments=' Для подключения только тестового магазина ЮKassa запусти python3 app/main.py --test-store. Введи ID, тестовый ключ и свой HTTPS-адрес возврата. Кнопка заказа создаёт локальную запись. Для тестового платежа нажми кнопку рядом с заказом, пройди оплату в тестовом магазине и проверь статус той же кнопкой.' if kind=='shop' else ''
    return {'app/main.py':(here/'studio_app.py').read_bytes(),
            'app/mode.json':json.dumps({'mode':kind}).encode(),
            'app/README.md':('Учебный проект «'+LABELS[kind]+'». Распакуй в отдельную папку, запусти python3 app/main.py и задай пароль в терминале. Открой http://127.0.0.1:8765 на том же компьютере. Только вымышленные данные. Один локальный профиль. База в ~/.coder-demo.'+payments).encode()}
