# AI-маркетолог в Telegram 24/7

Обезличенный учебный стартер: личный Telegram-бот принимает текст и голосовые,
создаёт посты, готовые PNG-карусели и хуки Reels и работает на Ubuntu VPS через
systemd. Он ничего не публикует автоматически.

## Что внутри

- один AI-бэкенд для контента: **Codex CLI**, вход через отдельный аккаунт ChatGPT;
- голосовые: распознавание через **Groq Whisper** с отдельным API-ключом;
- allowlist из одного или нескольких Telegram user_id;
- изолированные история и файлы каждого разрешённого пользователя;
- команды `/setup`, `/profile`, `/example`, `/post`, `/carousel`, `/reels`,
  `/pack`, `/new`, `/help`, `/doctor`;
- сборка и отправка 7–9 отдельных PNG-слайдов 1080 × 1350 по командам
  `/carousel` и `/pack`;
- приём документов и изображений, изменение и создание файлов в личной рабочей
  папке и отправка готовых файлов обратно в Telegram;
- ограничение входа 12 000 символов, файлов 20 МБ и разбиение длинных ответов;
- отдельный Linux-пользователь без sudo, автозапуск и restart-on-failure;
- диагностика без вывода секретов.

## Быстрый старт на чистой Ubuntu LTS

Склонируйте опубликованную ветку стартера и выполните:

```bash
git clone --branch ai-marketer-mini --single-branch https://github.com/dulmagalanova-svg/ai-team-codex-starter.git ai-marketer-mini-starter
cd ai-marketer-mini-starter
sudo bash install.sh
```

Установщик последовательно:

1. ставит Python, Pillow, шрифты, Git, curl и bubblewrap;
2. создаёт пользователя `ai-marketer` без sudo;
3. проверяет тесты и отсутствие секретов;
4. устанавливает официальный Codex CLI и запускает device-auth;
5. скрыто запрашивает BOT_TOKEN, Telegram ID и GROQ_API_KEY;
6. запускает `ai-marketer-agent.service` 24/7;
7. выполняет диагностику.

После установки напишите боту:

```text
/start
/post Как я навёл порядок в процессах команды
/carousel 7 ошибок при делегировании
/reels Почему собственник становится узким горлышком бизнеса
```

## Важно про оплату

ChatGPT-подписка и OpenAI API — разные продукты. Этот стартер **не использует
OpenAI API** и не обещает API-доступ по подписке. Он запускает локальный Codex CLI
и использует лимиты аккаунта ChatGPT, с которым ученик вошёл. Доступность и лимиты
зависят от текущего плана и настроек аккаунта.

Дополнительно нужны VPS и Groq API для голосовых. Точные актуальные цены сервисов
не зашиты в урок: проверяйте их перед покупкой.

## Документы

- [Урок 1: запуск — HTML](docs/LESSON-1-INSTALL.html)
- [Урок 2: личный стиль и контент — HTML](docs/LESSON-2-CONTENT.html)
- [Урок 1: исходный текст](docs/LESSON-1-INSTALL.md)
- [Урок 2: исходный текст](docs/LESSON-2-CONTENT.md)
- [Расходы](docs/COSTS.md)
- [Ограничения и поддержка](docs/LIMITATIONS.md)
- [Smoke-test](docs/SMOKE-TEST.md)
- [Фактический результат проверок](docs/SMOKE-EVIDENCE.md)
- [Read-only инвентаризация исходной схемы](docs/SOURCE-INVENTORY.md)
- [Удаление и отзыв ключей](docs/UNINSTALL-AND-REVOKE.md)

## Проверки разработчика

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests scripts *.py
bash -n install.sh update.sh start.sh uninstall.sh scripts/*.sh
python3 scripts/scan_secrets.py .
python3 scripts/smoke_test.py
```

Учебный стартер опубликован в ветке `ai-marketer-mini` репозитория
`dulmagalanova-svg/ai-team-codex-starter`. Production существующих агентов этой
веткой не изменяется.
