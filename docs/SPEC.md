# Spec: AI Team Codex Starter

## Objective

Создать отдельный учебный starter-репозиторий, из которого ученица сможет
локально запустить первого персонального AI-агента:

- мозг агента работает через Codex и авторизацию ChatGPT-подписки;
- общение идёт через собственного Telegram-бота;
- агент хранит роль, инструкции и рабочую память в отдельных файлах;
- MVP принимает текстовые сообщения только от владельца;
- установка и диагностика воспроизводимы и пригодны для урока.

Первая версия не переносит бизнес-специфичные функции Гермионы: управление LMS,
Timeweb, учениками, ChatPlace и персональными данными Дулмы.

## Assumptions

1. Целевая среда MVP — macOS, Windows через WSL2 или Ubuntu с Python 3.10+.
2. У ученицы есть ChatGPT-план, включающий Codex, и она самостоятельно проходит
   официальную авторизацию Codex на своём сервере.
3. Telegram-бот создаётся ученицей через BotFather; токен вводится локально на
   сервере и никогда не отправляется в Telegram или Git.
4. Первая версия поддерживает Codex. OpenRouter/DeepSeek будет отдельным адаптером,
   а не скрытой частью базового установщика.
5. Groq для распознавания голоса является необязательным дополнением.
6. Репозиторий сначала собирается и проверяется локально, затем публикуется в
   отдельный GitHub-репозиторий. Старый `intensiv-starter` не изменяется.

## Tech Stack

- Python 3.10+ без веб-фреймворка.
- Telegram Bot API через стандартную библиотеку Python.
- `codex exec --ephemeral` как простой учебный транспорт к Codex.
- `unittest` для модульных и интеграционных тестов без сетевых секретов.
- Bash только для небольших воспроизводимых install/doctor/rollback-команд.

## Commands

- Unit tests: `python3 -m unittest discover -s tests -v`
- Python syntax: `python3 -m compileall -q src tests`
- Shell syntax: `bash -n scripts/*.sh install.sh`
- Secret scan: `python3 scripts/scan_secrets.py .`
- Local doctor: `python3 doctor.py`
- Install: `./install.sh`

## Project Structure

```text
src/                  Python-ядро Telegram и Codex
tests/                модульные и интеграционные тесты
templates/            пример AGENTS.md
docs/                 спецификация, архитектура, установка, ошибки и уроки
configure.py          безопасный интерактивный конфигуратор
doctor.py             read-only диагностика
install.sh            локальный интерактивный установщик
README.md             быстрый старт и границы проекта
```

## Code Style

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class AgentPaths:
    workspace: str
    state: str
    attachments: str


def validate_agent_name(value: str) -> str:
    if not value.isascii() or not value.replace("-", "").isalnum():
        raise ValueError("agent name must contain only ASCII letters, digits, and dashes")
    return value
```

- Явные типы и небольшие функции.
- Конфигурация валидируется до запуска сети или дочернего процесса.
- Ошибки для пользователя не содержат токены, ключи и внутренние ответы API.
- Логи структурированы и не содержат содержимое личных сообщений по умолчанию.
- Бизнес-специфичные инструменты подключаются как расширения, не в ядре.

## Testing Strategy

- Каждый новый публичный метод сначала получает падающий тест.
- Unit: валидация конфигурации, allowlist владельца, состояние thread, пути файлов,
  очистка временных файлов, безопасные ошибки.
- Integration without network: поддельные Telegram/Codex transports проверяют
  полный цикл текстового сообщения.
- Installer на чистых macOS/WSL/Ubuntu проверяется перед стабильным релизом 1.0.
- Regression: повреждённое состояние, отсутствующая карточка, чужой Telegram ID.
- Релиз допускается только при зелёных Python-тестах, syntax checks и secret scan.

## Boundaries

### Always

- Создавать резервную копию перед обновлением установленного агента.
- Использовать отдельного Linux-пользователя, workspace, state и env для агента.
- Ограничивать Telegram по numeric owner user/chat ID.
- Хранить секреты в root-owned env-файле с правами `0600`.
- Проверять результат установки командой doctor и реальным Telegram smoke test.

### Ask first

- Публикация первой версии в публичный GitHub.
- Добавление внешней зависимости или нового облачного сервиса.
- Изменение модели оплаты/требований к ChatGPT-плану в учебных обещаниях.
- Включение Gbrain, OpenRouter или межагентных write-операций по умолчанию.

### Never

- Коммитить токены, пароли, bearer keys, SSH private keys, реальные chat/user IDs.
- Копировать LMS/Timeweb/ChatPlace-доступы или персональные данные учеников.
- Давать агенту общий passwordless `sudo ALL`.
- Выполнять команды, полученные из Telegram, как произвольный shell.
- Выдавать успешную установку без теста и doctor-проверки.

## Success Criteria

1. Конфигуратор локально принимает имя, Telegram token и owner ID.
2. Owner получает ответ на текст; чужие пользователи игнорируются.
3. Doctor показывает статус Codex auth, конфигурации и карточки роли.
4. Тесты и compileall зелёные; репозиторий не содержит секретов.
5. README содержит быстрый старт, границы и типовые ошибки.

## Open Questions

- Окончательное публичное название и лицензия репозитория.
- Делать ли репозиторий публичным сразу или сначала закрытым для пилотной группы.
- Какой способ авторизации Codex будет каноническим в уроке после теста на чистом
  ученическом сервере.
- Входит ли OpenRouter-адаптер в первый релиз или в релиз 1.1.
