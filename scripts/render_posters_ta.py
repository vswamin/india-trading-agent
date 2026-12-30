import os
import sys
import urllib.request
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = "assets/fonts"
FONT_REG = os.path.join(FONT_DIR, "NotoSansTamil-Regular.ttf")
FONT_BOLD = os.path.join(FONT_DIR, "NotoSansTamil-Bold.ttf")

NOTO_TAMIL_REG_URL = (
    "https://github.com/google/fonts/raw/main/ofl/notosanstamil/NotoSansTamil%5Bwdth%2Cwght%5D.ttf"
)

MODES = {
    "macro": {
        "input": "out/morning_brief_ta.txt",
        "output": "out/posters/tamil_macro_poster.png",
        "title": "இன்றைய காலை சந்தை சுருக்கம்",
        "subtitle": "India Market Brief  •  Morning Macro",
        "accent": (56, 189, 248),  # Sky blue
    },
    "retro": {
        "input": "out/retrospection_ta.txt",
        "output": "out/posters/tamil_retrospection_poster.png",
        "title": "இன்றைய சந்தை மீளாய்வு",
        "subtitle": "India Market Brief  •  Prediction vs. Reality",
        "accent": (0, 200, 150),   # Emerald
    },
}

WIDTH, HEIGHT = 1080, 1080
BG_COLOR = (12, 18, 30)
CARD_COLOR = (22, 32, 52)
TEXT_WHITE = (240, 244, 248)
TEXT_MUTED = (165, 180, 200)
DIVIDER = (50, 65, 90)


def ensure_font(path: str) -> str | None:
    if os.path.isfile(path):
        return path
    try:
        os.makedirs(FONT_DIR, exist_ok=True)
        urllib.request.urlretrieve(NOTO_TAMIL_REG_URL, FONT_REG)
        return FONT_REG if os.path.isfile(FONT_REG) else None
    except Exception as exc:
        print(f"[render_posters_ta] Could not fetch Tamil font: {exc}")
        return None


def load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in candidates:
        if p and os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def wrap_by_width(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            lines.append("")
            continue

        words = line.split(" ")
        current = ""
        for word in words:
            candidate = word if not current else f"{current} {word}"
            bbox = draw.textbbox((0, 0), candidate, font=font)
            if (bbox[2] - bbox[0]) <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines


def render_poster(mode: str) -> None:
    cfg = MODES[mode]
    if not os.path.isfile(cfg["input"]):
        print(f"[Tamil Poster] Missing input file: {cfg['input']}; skipping.")
        return
