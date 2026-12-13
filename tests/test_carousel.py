import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.carousel import CarouselError, extract_carousel_manifest, render_carousel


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
    def test_extracts_manifest_and_removes_private_json_from_answer(self):
        answer = "Текст карусели для владельца.\n\n" + manifest_block(8)

        clean, slides = extract_carousel_manifest(answer)

        self.assertEqual("Текст карусели для владельца.", clean)
        self.assertEqual(8, len(slides))
        self.assertEqual("Заголовок слайда 1", slides[0].title)
        self.assertNotIn("CAROUSEL_PNG_JSON", clean)

    def test_rejects_manifest_outside_seven_to_nine_slides(self):
        for count in (6, 10):
            with self.subTest(count=count):
                with self.assertRaises(CarouselError):
                    extract_carousel_manifest(manifest_block(count))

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


if __name__ == "__main__":
    unittest.main()
