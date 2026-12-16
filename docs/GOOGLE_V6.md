# Google v6 · Calendar и Drive для учебного Telegram-бота

Для урока 2.12. Это интеграция через Google Workspace CLI, не MCP-сервер
и не приложение ChatGPT. Бот показывает до пяти событий и ищет файлы по
названию. Нет отправки почты, записи в календарь или правки документов.
Ответы идут владельцу в личный чат, минуя модель, историю диалога и отправку файлов.

## 1. Проверьте сервер

Только для своего учебного Ubuntu VPS c Python 3.10+ и systemd. Не запускайте
на компьютере, сервере команды или у чужого бота. Сначала сделайте снимок VPS.
Не показывайте секреты, коды и ссылки входа на записи.

```bash
systemctl show ai-agent.service -p ActiveState -p User -p WorkingDirectory --no-pager
```

- Если уже видите `ai-lesson` и `/opt/ai-team-google-v6`, переходите к шагу 3.
- Для перехода нужен работающий бот из `/root/ai-team-codex-starter`,
  пользователь root (в выводе может быть пусто). Для остальных установок остановитесь.
- Если нет файла `google_v6.py`, сначала [обновите базовый стартер](../README.md#обновление-уже-установленного-агента)
  и проверьте, что этот бот отвечает. Обновление кода само по себе Google не включает.

## 2. Подготовьте профили и переключите службу

Команды выполняет администратор учебного VPS по одной. Эти шаги заменяют
скачивание ZIP из старой версии урока. Не смешивайте два способа установки.

```bash
python3 -I /root/ai-team-codex-starter/google_v6.py --check
```

Только после CHECK_OK запустите подготовку. Она создаёт отдельную папку
и две системные учётные записи, не останавливая бота.

```bash
python3 -I /root/ai-team-codex-starter/google_v6.py --prepare
```

После PREPARED проверьте Codex и войдите от имени бота (не копируйте авторизацию root).
Если Codex не найден, установите его в системный путь или отдельно для ai-lesson.
Выйдите из профиля бота перед переключением.

```bash
cd /opt/ai-team-google-v6
runuser -u ai-lesson -- env -i HOME=/var/lib/ai-lesson USER=ai-lesson LANG=C.UTF-8 PATH=/var/lib/ai-lesson/.local/bin:/usr/local/bin:/usr/bin:/bin /bin/bash
codex --version
codex login --device-auth
codex login status
exit
```

Только после успешного входа, снова от root, когда бот не занят:

```bash
python3 -I /root/ai-team-codex-starter/google_v6.py --activate
```

Короткая остановка службы: в новую папку копируются .env с обновлёнными путями,
agent-workspace и .state. Исходная папка остаётся для отката. Не запускайте второй
экземпляр. После V6_ACTIVE проверьте /start и обычный вопрос в Telegram. До входа
в Google команда /calendar должна сообщить, что Google не подключён.

## 3. Подключите Google

Откройте отдельный профиль Google с сервера от root:

```bash
cd /opt/ai-team-google-v6
runuser -u ai-google -- env -i HOME=/var/lib/ai-google USER=ai-google LANG=C.UTF-8 PATH=/var/lib/ai-google/.local/bin:/usr/local/bin:/usr/bin:/bin /bin/bash
```

По [инструкции Google](https://developers.google.com/workspace/guides/workspace-cli)
или шагам 2–5 урока настройте проект, OAuth и gwscli в
`/var/lib/ai-google/.local/bin/gwscli`. Используйте отдельный учебный аккаунт
без прежних расширенных прав. Не передавайте файлы авторизации боту.
Для входа на удалённом сервере используйте SSH-туннель из урока.

```bash
gwscli calendar list_events --help
gwscli drive search_files --help
gwscli auth login calendar drive --bundle=readonly
gwscli auth status
python3 -B google_workspace_setup.py
```

Дождитесь GOOGLE_READ_OK. При ошибке не расширяйте права. Создайте тестовое событие
и файл «Проверка MCP 731». В личном чате владельца отправьте по отдельности:

- `/google` — подсказка, а не проверка авторизации.
- `/calendar` — сверьте название события и время.
- `/drive Проверка MCP` — сверьте название и ссылку.

Пустой ответ не подтверждает, что выбран нужный аккаунт.

## Отключение и откат

В профиле ai-google из папки /opt/ai-team-google-v6 выполните
`python3 -B google_workspace_setup.py --disable`. Новые запросы будут заблокированы.
Для отзыва прав отдельно отключите доступ приложения в аккаунте Google.

Если после переключения нужен возврат к исходной службе, выполните от root
`python3 -I /root/ai-team-codex-starter/google_v6.py --rollback`.
При OLD_ACTIVE повторять не нужно. Старая версия запустится со старыми данными
и правами root. Новая история останется отдельно, автоматического объединения нет.
