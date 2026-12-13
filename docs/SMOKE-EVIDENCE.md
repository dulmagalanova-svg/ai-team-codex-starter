# Свидетельство проверки сборки

Дата: 2026-12-13 UTC.

## Пройдено в среде сборки

- `python3 -m unittest discover -s tests -p 'test_*.py' -v`: 69 тестов, 0 ошибок на финальном прогоне;
- Python compileall: PASS;
- bash syntax для installer/start/update/uninstall/verify: PASS;
- secret/client-marker scan: PASS;
- offline end-to-end: `/start`, text, voice, deny, persisted offset и новый процесс: PASS.
- отдельный автоматический сценарий «принять текстовый файл → изменить его → вернуть
  документом в Telegram»: PASS.
- отдельный автоматический сценарий `/carousel` → семь PNG-файлов 1080 × 1350 →
  отправка каждого файла в Telegram: PASS.
- визуально проверены обложка, обычный слайд и финальный CTA: текст читается и не
  обрезается.

## Не проверено в этой среде

`LIVE_CLEAN_UBUNTU_SMOKE=NOT_RUN`: нет выделенного чистого VPS, тестовых Telegram,
ChatGPT/Codex и Groq-аккаунтов. Поэтому живые шаги install → Telegram → voice →
reboot → deny не заявляются как пройденные. Чек-лист находится в `SMOKE-TEST.md`.
