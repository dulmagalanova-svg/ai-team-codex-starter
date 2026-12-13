"""Trusted, deterministic PNG renderer for Telegram carousel drafts."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


WIDTH = 1080
HEIGHT = 1350
MARGIN = 70
BG = (26, 26, 26)
PANEL = (36, 36, 36)
WHITE = (255, 255, 255)
GRAY = (190, 190, 190)
MUTED = (140, 140, 140)
YELLOW = (220, 180, 40)
FONT_BOLD = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
FONT_REGULAR = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
BLOCK = re.compile(
    r"\[\[CAROUSEL_PNG_JSON\]\]\s*(.*?)\s*\[\[/CAROUSEL_PNG_JSON\]\]",
    flags=re.DOTALL,
)
OPEN_BLOCK = "[[CAROUSEL_PNG_JSON]]"


class CarouselError(ValueError):
    """Raised when a carousel manifest or render request is unsafe or invalid."""


@dataclass(frozen=True)
class Slide:
    title: str
    body: str


SLIDE_MARKER = re.compile(
    r"(?im)^\s*(?:#{1,3}\s*)?(?:слайд\s*)?(\d{1,2})\s*[.:)\-–—]*\s*(.*)$"
)


def parse_numbered_slides(text: str) -> list[Slide]:
    """Parse an already written 7–9 slide brief without asking a model to rewrite it."""
    source = str(text).strip()
    matches = list(SLIDE_MARKER.finditer(source))
    if not 7 <= len(matches) <= 9:
        return []
    numbers = [int(match.group(1)) for match in matches]
    if numbers != list(range(1, len(matches) + 1)):
        return []
    slides: list[Slide] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
        inline = match.group(2).strip()
        following = source[match.end():end].strip()
        lines = [line.strip(" \t-–—•") for line in following.splitlines() if line.strip()]
        title = inline or (lines.pop(0) if lines else "")
        if not title:
            return []
        body = " ".join(lines)
        if len(title) > 140 or len(body) > 600:
            return []
        slides.append(Slide(title=title, body=body))
    return slides


def _clean_text(value: object, field: str, limit: int) -> str:
    if not isinstance(value, str):
        raise CarouselError(f"carousel {field} must be text")
    text = " ".join(value.split()).strip()
    if not text or len(text) > limit:
        raise CarouselError(f"carousel {field} is empty or too long")
    if any(ord(character) < 32 for character in text):
        raise CarouselError(f"carousel {field} contains control characters")
    return text


def extract_carousel_manifest(answer: str) -> tuple[str, list[Slide]]:
    """Remove one private JSON block from an answer and return validated slides."""
    matches = list(BLOCK.finditer(str(answer)))
    if len(matches) != 1:
        raise CarouselError("carousel JSON block is missing or duplicated")
    raw = matches[0].group(1)
    if len(raw) > 24_000:
        raise CarouselError("carousel JSON block is too large")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise CarouselError("carousel JSON block is invalid") from error
    items = payload.get("slides") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= 9:
        raise CarouselError("carousel render request must contain 1 to 9 slides")
    slides = []
    for item in items:
        if not isinstance(item, dict):
            raise CarouselError("carousel slide must be an object")
        slides.append(
            Slide(
                title=_clean_text(item.get("title"), "title", 140),
                body=_clean_text(item.get("body"), "body", 600),
            )
        )
    clean = BLOCK.sub("", str(answer), count=1)
    clean = "\n".join(line.rstrip() for line in clean.splitlines()).strip()
    return clean, slides


def strip_carousel_metadata(answer: str) -> str:
    """Remove private renderer metadata even when its JSON is malformed."""
    text = BLOCK.sub("", str(answer))
    if OPEN_BLOCK in text:
        text = text.split(OPEN_BLOCK, 1)[0]
    return "\n".join(line.rstrip() for line in text.splitlines()).strip()


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    if not path.is_file():
        raise CarouselError(f"required font is missing: {path.name}")
    return ImageFont.truetype(str(path), size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textbbox((0, 0), candidate, font=font)[2] <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        if draw.textbbox((0, 0), word, font=font)[2] <= max_width:
            current = word
            continue
        chunk = ""
        for character in word:
            candidate = chunk + character
            if chunk and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
                lines.append(chunk)
                chunk = character
            else:
                chunk = candidate
        current = chunk
    if current:
        lines.append(current)
    return lines


def _line_height(draw: ImageDraw.ImageDraw, font) -> int:
    box = draw.textbbox((0, 0), "Ау", font=font)
    return box[3] - box[1]


def _layout(draw: ImageDraw.ImageDraw, slide: Slide, cover: bool):
    for reduction in range(0, 17, 2):
        title_size = (64 if cover else 52) - reduction
        body_size = (34 if cover else 32) - reduction // 2
        title_font = _font(FONT_BOLD, max(title_size, 36))
        body_font = _font(FONT_REGULAR, max(body_size, 24))
        title_lines = _wrap(draw, slide.title, title_font, WIDTH - 2 * MARGIN)
        body_lines = _wrap(draw, slide.body, body_font, WIDTH - 2 * MARGIN - 30)
        title_step = int(_line_height(draw, title_font) * 1.24)
        body_step = int(_line_height(draw, body_font) * 1.48)
        total = len(title_lines) * title_step + 58 + len(body_lines) * body_step
        if total <= 890:
            return title_font, body_font, title_lines, body_lines, title_step, body_step, total
    raise CarouselError("carousel text does not fit the slide")


def _photo_background(path: Path) -> Image.Image:
    with Image.open(path) as source:
        source = ImageOps.exif_transpose(source).convert("RGB")
        image = ImageOps.fit(
            source,
            (WIDTH, HEIGHT),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.35),
        )
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    for y in range(HEIGHT):
        if y < int(HEIGHT * 0.38):
            alpha = 35
        else:
            progress = (y - HEIGHT * 0.38) / (HEIGHT * 0.62)
            alpha = int(35 + 215 * min(1.0, progress ** 1.15))
        overlay_draw.line((0, y, WIDTH, y), fill=(0, 0, 0, alpha))
    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _render_slide(
    slide: Slide,
    index: int,
    total: int,
    destination: Path,
    photo_path: Path | None = None,
) -> None:
    image = _photo_background(photo_path) if photo_path else Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)
    cover = index == 1
    final = index == total
    title_font, body_font, title_lines, body_lines, title_step, body_step, total_h = _layout(
        draw, slide, cover
    )

    small = _font(FONT_REGULAR, 24)
    counter = f"{index}/{total}"
    counter_width = draw.textbbox((0, 0), counter, font=small)[2]
    draw.text(
        (WIDTH - MARGIN - counter_width, 44),
        counter,
        fill=WHITE if photo_path else MUTED,
        font=small,
    )

    if photo_path:
        y = max(260, HEIGHT - total_h - 125)
    elif cover:
        draw.rounded_rectangle((MARGIN, 150, 305, 204), radius=27, fill=YELLOW)
        pill_font = _font(FONT_BOLD, 23)
        draw.text((MARGIN + 27, 164), "ПОСТ-КАРУСЕЛЬ", fill=BG, font=pill_font)
        y = max(285, (HEIGHT - total_h) // 2 + 60)
    else:
        y = max(245, (HEIGHT - total_h) // 2)
        draw.rectangle((MARGIN, y, MARGIN + 7, y + total_h), fill=YELLOW)
        y += 4

    text_x = MARGIN if cover else MARGIN + 40
    max_x = WIDTH - MARGIN
    for line in title_lines:
        draw.text((text_x, y), line, fill=YELLOW if photo_path else WHITE, font=title_font)
        y += title_step
    y += 45
    if cover and not photo_path:
        draw.rectangle((text_x, y - 18, min(max_x, text_x + 210), y - 12), fill=YELLOW)
    for line in body_lines:
        body_fill = WHITE if photo_path or final else GRAY
        draw.text((text_x, y), line, fill=body_fill, font=body_font)
        y += body_step

    if final and not photo_path:
        draw.rounded_rectangle(
            (MARGIN, HEIGHT - 160, WIDTH - MARGIN, HEIGHT - 90),
            radius=30,
            outline=YELLOW,
            width=3,
        )
        footer_font = _font(FONT_BOLD, 26)
        footer = "СОХРАНИТЕ, ЧТОБЫ ВЕРНУТЬСЯ"
        footer_width = draw.textbbox((0, 0), footer, font=footer_font)[2]
        draw.text(((WIDTH - footer_width) // 2, HEIGHT - 140), footer, fill=YELLOW, font=footer_font)

    handle = "@author"
    handle_width = draw.textbbox((0, 0), handle, font=small)[2]
    draw.text(
        ((WIDTH - handle_width) // 2, HEIGHT - 54),
        handle,
        fill=WHITE if photo_path else MUTED,
        font=small,
    )

    image.save(destination, format="PNG", optimize=True)


def render_carousel(
    slides: list[Slide],
    output_dir: Path,
    photo_paths: list[Path] | None = None,
) -> list[Path]:
    """Render a validated manifest into individual 1080x1350 PNG files."""
    if not 1 <= len(slides) <= 9:
        raise CarouselError("carousel render request must contain 1 to 9 slides")
    output_dir = Path(output_dir)
    if output_dir.is_symlink():
        raise CarouselError("carousel output directory cannot be a symlink")
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    output_dir.chmod(0o700)
    photos = []
    for candidate in photo_paths or []:
        path = Path(candidate)
        if not path.is_file() or path.is_symlink():
            continue
        try:
            with Image.open(path) as source:
                source.verify()
        except (OSError, ValueError, SyntaxError):
            continue
        photos.append(path)
    files = []
    for index, slide in enumerate(slides, 1):
        destination = output_dir / f"slide-{index:02d}.png"
        temporary = destination.with_suffix(".png.tmp")
        photo = photos[(index - 1) % len(photos)] if photos else None
        _render_slide(slide, index, len(slides), temporary, photo_path=photo)
        temporary.chmod(0o600)
        os.replace(temporary, destination)
        files.append(destination)
    return files
