# Свидетельство проверки сборки

Дата: 2026-12-12 UTC.

## Пройдено в среде сборки

- `python3 -m unittest discover -s tests -p 'test_*.py' -v`: 63 теста, 0 ошибок на финальном прогоне;
- Python compileall: PASS;
- bash syntax для installer/start/update/uninstall/verify: PASS;
- secret/client-marker scan: PASS;
- offline end-to-end: `/start`, text, voice, deny, persisted offset и новый процесс: PASS.
- отдельный автоматический сценарий «принять текстовый файл → изменить его → вернуть
  документом в Telegram»: PASS.

## Не проверено в этой среде

`LIVE_CLEAN_UBUNTU_SMOKE=NOT_RUN`: нет выделенного чистого VPS, тестовых Telegram,
ChatGPT/Codex и Groq-аккаунтов. Поэтому живые шаги install → Telegram → voice →
reboot → deny не заявляются как пройденные. Чек-лист находится в `SMOKE-TEST.md`.
