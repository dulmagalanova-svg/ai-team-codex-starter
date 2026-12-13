import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


class LessonDocumentsTest(unittest.TestCase):
    def test_lesson_one_is_recording_ready_and_has_copy_buttons(self):
        markdown = (DOCS / "LESSON-1-INSTALL.md").read_text(encoding="utf-8")
        html = (DOCS / "LESSON-1-INSTALL.html").read_text(encoding="utf-8")
        for marker in (
            "BotFather",
            "Ubuntu 24.04 LTS",
            "Что будет готово после урока",
            "Timeweb Cloud — основной вариант",
            "Нидерланды, Амстердам",
            "NL-30",
            "909 ₽ в месяц",
            "$0.50 в день",
            "$15 за 30 дней",
            "российской банковской картой",
            "СБП",
            "git clone",
            "bash install.sh",
            "device-auth",
            "systemctl is-active ai-marketer-agent.service",
            "reboot",
            "bash update.sh",
            "uninstall.sh",
            "Если сразу появился",
            "FAILED",
            "git pull --ff-only origin ai-marketer-mini",
            "ai-marketer-mini-starter.failed-$stamp",
            "bash install.sh",
            "--branch ai-marketer-mini --single-branch",
            "https://github.com/dulmagalanova-svg/ai-team-codex-starter.git",
            "Исправь текст в этом файле и верни мне готовый файл",
            "12 декабря 2026",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, markdown)
                self.assertIn(marker, html)
        self.assertNotIn("2990 ₽", markdown)
        self.assertNotIn("60–90 минут", markdown)
        self.assertNotIn("ССЫЛКА_РЕПОЗИТОРИЯ", markdown)
        self.assertNotIn("nano ", markdown)
        self.assertGreaterEqual(html.count('class="copy"'), 12)
        self.assertIn("navigator.clipboard", html)

    def test_lesson_two_is_telegram_only_after_installation(self):
        markdown = (DOCS / "LESSON-2-CONTENT.md").read_text(encoding="utf-8")
        html = (DOCS / "LESSON-2-CONTENT.html").read_text(encoding="utf-8")
        for marker in (
            "Что будет готово после урока",
            "/doctor",
            "/help",
            "/setup",
            "/profile",
            "/example",
            "/post",
            "/carousel",
            "/reels",
            "/pack",
            "7–9 слайдов",
            "ровно пять хуков",
            "до 1 000 символов",
            "до 12 000 символов",
            "до 20 МБ",
            "/pack Используй только факты из предыдущей голосовой",
            "верни отдельным файлом post.md",
            "Профиль: заполнен",
            "Голосовые: настроены",
            "ничего не публикует автоматически",
            "готовые PNG",
            "1080 × 1350",
            "присылает каждый слайд отдельным PNG-файлом",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, markdown)
                self.assertIn(marker, html)
        self.assertNotIn("nano ", markdown)
        self.assertNotIn("ssh root@", markdown)
        self.assertNotIn("2990 ₽", markdown)
        self.assertNotIn("ССЫЛКА_РЕПОЗИТОРИЯ", markdown)
        self.assertNotIn("Из этой голосовой сделай /pack", markdown)
        self.assertGreaterEqual(html.count('class="copy"'), 10)


if __name__ == "__main__":
    unittest.main()
