"""Owner-managed brand profile stored inside the private workspace."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path


MAX_PROFILE_FIELD_CHARS = 1_000
MAX_EXAMPLE_CHARS = 12_000
PROFILE_FIELDS = (
    ("author", "1/6. Кто вы и в какой роли пишете?"),
    ("audience", "2/6. Для какой аудитории вы создаёте контент?"),
    ("product", "3/6. Какой продукт или услугу вы продвигаете?"),
    ("tone", "4/6. Каким должен быть тон: спокойным, прямым, разговорным или другим?"),
    ("restrictions", "5/6. Какие слова, клише, обещания и темы запрещены?"),
    ("cta", "6/6. Какое действие обычно предложить читателю?"),
)
PROFILE_LABELS = {
    "author": "Автор и роль",
    "audience": "Аудитория",
    "product": "Продукт",
    "tone": "Тон",
    "restrictions": "Запреты",
    "cta": "CTA",
}


class ProfileError(ValueError):
    """Raised when owner-provided profile data is invalid."""


def _secure_dir(path: Path) -> None:
    if path.is_symlink():
        raise ProfileError(f"Небезопасная ссылка вместо папки: {path.name}")
    if path.exists() and not path.is_dir():
        raise ProfileError(f"Ожидалась папка: {path.name}")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)


def _atomic_text(path: Path, text: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.chmod(0o600)
    os.replace(temporary, path)


def _atomic_json(path: Path, value: object) -> None:
    _atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


class ProfileStore:
    """Runs the Telegram questionnaire and preserves profile examples."""

    def __init__(self, workspace: Path, state: Path):
        self.workspace = Path(workspace)
        self.state = Path(state)
        self.profile_dir = self.workspace / "profile"
        _secure_dir(self.profile_dir)
        _secure_dir(self.state)
        self.profile_file = self.profile_dir / "brand-profile.md"
        self.examples_file = self.profile_dir / "example-posts.md"
        self.setup_file = self.state / "brand-profile-setup.json"

    def start_setup(self) -> str:
        _atomic_json(self.setup_file, {"index": 0, "answers": {}})
        return (
            "Настроим AI-маркетолога за 6 коротких ответов. "
            "Чтобы начать заново, снова отправьте /setup.\n\n"
            + PROFILE_FIELDS[0][1]
        )

    def setup_pending(self) -> bool:
        return self.setup_file.is_file() and not self.setup_file.is_symlink()

    def _setup_state(self) -> dict:
        try:
            value = json.loads(self.setup_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError) as error:
            raise ProfileError("Анкета повреждена. Отправьте /setup и начните заново.") from error
        if not isinstance(value, dict):
            raise ProfileError("Анкета повреждена. Отправьте /setup и начните заново.")
        return value

    def accept_setup_answer(self, answer: str) -> str:
        text = str(answer).strip()
        if not text:
            return "Ответ не должен быть пустым. " + PROFILE_FIELDS[self._setup_state()["index"]][1]
        if len(text) > MAX_PROFILE_FIELD_CHARS:
            return (
                f"Ответ слишком длинный. Сократите его до {MAX_PROFILE_FIELD_CHARS} символов.\n\n"
                + PROFILE_FIELDS[self._setup_state()["index"]][1]
            )
        state = self._setup_state()
        index = state.get("index")
        answers = state.get("answers")
        if not isinstance(index, int) or not 0 <= index < len(PROFILE_FIELDS) or not isinstance(answers, dict):
            raise ProfileError("Анкета повреждена. Отправьте /setup и начните заново.")
        key, _question = PROFILE_FIELDS[index]
        answers[key] = text
        index += 1
        if index < len(PROFILE_FIELDS):
            _atomic_json(self.setup_file, {"index": index, "answers": answers})
            return "Сохранено.\n\n" + PROFILE_FIELDS[index][1]
        lines = ["# Личный профиль бренда", ""]
        for field, _ in PROFILE_FIELDS:
            lines.extend([f"## {PROFILE_LABELS[field]}", answers[field], ""])
        _atomic_text(self.profile_file, "\n".join(lines).rstrip() + "\n")
        self.setup_file.unlink(missing_ok=True)
        return (
            "Профиль сохранён. Теперь добавьте 3–5 своих сильных текстов командой "
            "/example <текст>, затем проверьте /profile."
        )

    def add_example(self, example: str) -> int:
        text = str(example).strip()
        if not text:
            raise ProfileError("После /example добавьте текст хорошего авторского поста.")
        if len(text) > MAX_EXAMPLE_CHARS:
            raise ProfileError(
                f"Пример слишком длинный. Сократите его до {MAX_EXAMPLE_CHARS} символов."
            )
        current = "# Примеры авторского контента\n\n"
        if self.examples_file.is_file() and not self.examples_file.is_symlink():
            current = self.examples_file.read_text(encoding="utf-8").rstrip() + "\n\n"
        count = len(re.findall(r"^## Пример \d+$", current, flags=re.MULTILINE)) + 1
        current += f"## Пример {count}\n{text}\n"
        _atomic_text(self.examples_file, current)
        return count

    def examples_count(self) -> int:
        if not self.examples_file.is_file() or self.examples_file.is_symlink():
            return 0
        return len(
            re.findall(
                r"^## Пример \d+$",
                self.examples_file.read_text(encoding="utf-8"),
                flags=re.MULTILINE,
            )
        )

    def summary(self) -> str:
        count = self.examples_count()
        if not self.profile_file.is_file() or self.profile_file.is_symlink():
            return (
                "Профиль: не заполнен\n"
                f"Примеров: {count}\n"
                "Отправьте /setup, чтобы настроить маркетолога."
            )
        profile = self.profile_file.read_text(encoding="utf-8").strip()
        return f"Профиль: заполнен\nПримеров: {count}\n\n{profile}"
