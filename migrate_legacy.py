#!/usr/bin/env python3
"""Interactive migration from the old Claude/Dashi intensive starter."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.legacy_migration import MigrationError, apply_migration, inspect_legacy


def main() -> int:
    parser = argparse.ArgumentParser(description="Перенос старого агента в Codex starter")
    parser.add_argument("source", type=Path, help="путь к старому intensiv-starter")
    parser.add_argument("--dry-run", action="store_true", help="только проверить, без записи")
    parser.add_argument("--yes", action="store_true", help="не запрашивать подтверждение")
    args = parser.parse_args()
    target = Path(__file__).resolve().parent
    try:
        plan = inspect_legacy(args.source)
        print("Проверка пройдена.")
        print(f"Агент: {plan.agent_name}")
        print(f"Владелец Telegram ID: {plan.owner_id}")
        print(f"Текстовых файлов контекста: {len(plan.context_files)}")
        print("Токен найден и проверен, его значение не выводится.")
        if args.dry_run:
            apply_migration(plan, target, dry_run=True)
            print("DRY RUN: файлы не изменялись.")
            return 0
        if not args.yes:
            answer = input(
                "Продолжить перенос в этот Codex starter? Старый проект останется без изменений [y/N]: "
            ).strip().lower()
            if answer not in {"y", "yes", "д", "да"}:
                print("Перенос отменён, файлы не изменялись.")
                return 1
        apply_migration(plan, target)
    except (MigrationError, OSError, UnicodeError) as error:
        print(f"ОШИБКА: {error}")
        return 1
    print("Перенос выполнен локально.")
    print("До запуска нового бота остановите старый Telegram-процесс.")
    print("Затем выполните: codex login, python3 doctor.py и ./start.sh")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
