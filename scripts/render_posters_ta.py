import os
import urllib.request
from PIL import Image, ImageDraw, ImageFont

INPUT_TXT = "out/retrospection_ta.txt"
OUTPUT_PNG = "out/posters/tamil_retrospection_poster.png"

FONT_DIR = "assets/fonts"
FONT_REG = os.path.join(FONT_DIR, "NotoSansTamil-Regular.ttf")
FONT_BOLD = os.path.join(FONT_DIR, "NotoSansTamil-Bold.ttf")

# Optional fallback download if fonts aren't committed yet
NOTO_TAMIL_REG_URL = (
    "https://github.com/google/fonts/raw/main/ofl/notosanstamil/NotoSansTamil%5Bwdth%2Cwght%5D.ttf"
)

WIDTH, HEIGHT = 1080, 1080
BG_COLOR = (12, 18, 30)
CARD_COLOR = (22, 32, 52)
ACCENT = (0, 200, 150)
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


def main() -> None:
    if not os.path.isfile(INPUT_TXT):
        print(f"[render_posters_ta] Missing {INPUT_TXT}; skipping.")
        return

    os.makedirs(os.path.dirname(OUTPUT_PNG), exist_ok=True)
    ensure_font(FONT_REG)

    with open(INPUT_TXT, "r", encoding="utf-8") as f:
        text = f.read().strip()

    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)

    # Card + accent bar
    draw.rounded_rectangle([40, 40, WIDTH - 40, HEIGHT - 40], radius=28, fill=CARD_COLOR)
    draw.rounded_rectangle([40, 40, WIDTH - 40, 56], radius=8, fill=ACCENT)

    font_title = load_font([FONT_BOLD, FONT_REG], 42)
    font_sub = load_font([FONT_REG], 24)
    font_body = load_font([FONT_REG], 26)
    font_footer = load_font([FONT_REG], 20)

    # Header
    draw.text((80, 88), "இன்றைய சந்தை மீளாய்வு", font=font_title, fill=TEXT_WHITE)
    draw.text((80, 148), "India Market Brief  •  Prediction vs. Reality", font=font_sub, fill=ACCENT)
    draw.line([(80, 195), (WIDTH - 80, 195)], fill=DIVIDER, width=2)

    # Body
    max_width = WIDTH - 160
    wrapped_lines = wrap_by_width(draw, text, font_body, max_width)

    y = 225
    line_height = 44
    max_y = HEIGHT - 125

    for line in wrapped_lines:
        if y + line_height > max_y:
            draw.text((80, y), "…", font=font_body, fill=TEXT_MUTED)
            break
        if line:
            draw.text((80, y), line, font=font_body, fill=TEXT_WHITE)
        y += line_height

    # Footer
    draw.line([(80, HEIGHT - 105), (WIDTH - 80, HEIGHT - 105)], fill=DIVIDER, width=2)
    draw.text((80, HEIGHT - 85), "https://vswamin.github.io/india-brief-site/", font=font_footer, fill=TEXT_MUTED)

    img.save(OUTPUT_PNG, format="PNG")
    print(f"[render_posters_ta] Saved {OUTPUT_PNG}")


if __name__ == "__main__":
    main()
