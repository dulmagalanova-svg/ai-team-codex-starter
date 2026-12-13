import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.carousel import (
    CarouselError,
    extract_carousel_manifest,
    parse_numbered_slides,
    render_carousel,
)


def manifest_block(count=7):
    slides = [
        {
            "title": f"Заголовок слайда {index}",
            "body": f"Короткий подтверждённый текст для слайда {index} без выдуманных фактов.",
        }
        for index in range(1, count + 1)
    ]
    payload = json.dumps({"slides": slides}, ensure_ascii=False)
    return f"[[CAROUSEL_PNG_JSON]]\n{payload}\n[[/CAROUSEL_PNG_JSON]]"


class CarouselTest(unittest.TestCase):
    def test_parses_ready_numbered_slide_text_without_rewriting(self):
        text = "\n\n".join(
            f"Слайд {number}\nЗаголовок {number}\nТочный текст {number}."
            for number in range(1, 8)
        )

        slides = parse_numbered_slides(text)

        self.assertEqual(7, len(slides))
        self.assertEqual("Заголовок 1", slides[0].title)
        self.assertEqual("Точный текст 1.", slides[0].body)

    def test_extracts_manifest_and_removes_private_json_from_answer(self):
        answer = "Текст карусели для владельца.\n\n" + manifest_block(8)

        clean, slides = extract_carousel_manifest(answer)

        self.assertEqual("Текст карусели для владельца.", clean)
        self.assertEqual(8, len(slides))
        self.assertEqual("Заголовок слайда 1", slides[0].title)
        self.assertNotIn("CAROUSEL_PNG_JSON", clean)

    def test_rejects_manifest_outside_seven_to_nine_slides(self):
        for count in (0, 10):
            with self.subTest(count=count):
                with self.assertRaises(CarouselError):
                    extract_carousel_manifest(manifest_block(count))

    def test_single_slide_revision_can_be_rendered(self):
        _clean, slides = extract_carousel_manifest(manifest_block(1))
        with tempfile.TemporaryDirectory() as directory:
            files = render_carousel(slides, Path(directory))

            self.assertEqual(1, len(files))
            self.assertEqual("slide-01.png", files[0].name)

    def test_renderer_creates_separate_instagram_portrait_png_files(self):
        _clean, slides = extract_carousel_manifest(manifest_block(7))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)

            files = render_carousel(slides, output)

            self.assertEqual(7, len(files))
            for index, path in enumerate(files, 1):
                self.assertEqual(f"slide-{index:02d}.png", path.name)
                self.assertTrue(path.is_file())
                with Image.open(path) as image:
                    self.assertEqual("PNG", image.format)
                    self.assertEqual((1080, 1350), image.size)

    def test_renderer_uses_user_photos_as_slide_backgrounds(self):
        _clean, slides = extract_carousel_manifest(manifest_block(7))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            photos = []
            for number, color in enumerate(
                [(220, 40, 40), (40, 180, 40), (40, 40, 220)], 1
            ):
                path = root / f"photo-{number}.jpg"
                Image.new("RGB", (900, 1200), color).save(path)
                photos.append(path)
            broken = root / "broken.jpg"
            broken.write_text("not an image", encoding="utf-8")

            files = render_carousel(
                slides,
                root / "out",
                photo_paths=[broken, *photos],
            )

            for path, channel in zip(files[:3], range(3)):
                with Image.open(path) as image:
                    color = image.getpixel((540, 250))
                    self.assertGreater(color[channel], max(color[(channel + 1) % 3], color[(channel + 2) % 3]) * 2)


if __name__ == "__main__":
    unittest.main()
