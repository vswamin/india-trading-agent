import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS_POSTERS = ROOT / "assets" / "posters"
ASSETS_FONTS = ROOT / "assets" / "fonts"
OUT_DIR = ROOT / "out" / "posters"

SPECS = {
    "linkedin": ("linkedin_16x9.png", (1920, 1080)),
    "x": ("x_16x9.png", (1920, 1080)),
    "instagram": ("instagram_1x1.png", (1080, 1080)),
    "threads": ("threads_4x5.png", (1080, 1350)),
}

BG_DARK = "#0B101B"
PANEL_SLATE = "#162238"
EMERALD = "#00E5A0"
AMBER = "#F5B700"
TEXT_WHITE = "#F8FAFC"
TEXT_MUTED = "#94A3B8"


def load_font(filename: str, size: int) -> ImageFont.FreeTypeFont:
    font_path = ASSETS_FONTS / filename
    if font_path.exists():
        return ImageFont.truetype(str(font_path), size=size)
    return ImageFont.load_default()


def wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    words = text.split()
    lines, current = [], []
    for word in words:
        candidate = " ".join(current + [word])
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if bbox[2] - bbox[0] <= max_width or not current:
            current.append(word)
        else:
            lines.append(" ".join(current))
            current = [word]
    if current:
        lines.append(" ".join(current))
    return lines


def render_channel(channel: str, filing: dict) -> Path:
    template_name, size = SPECS[channel]
    template_path = ASSETS_POSTERS / template_name
    if template_path.exists():
        img = Image.open(template_path).convert("RGBA").resize(size, Image.Resampling.LANCZOS)
    else:
        img = Image.new("RGBA", size, BG_DARK)

    draw = ImageDraw.Draw(img)
    w, h = size

    # Bottom/top dark scrims so dynamic text stays legible over any template
    pad_x = int(w * 0.05)
    card_h = int(h * 0.24)
    card_y0 = h - card_h - int(h * 0.05)
    card_y1 = h - int(h * 0.05)

    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.rounded_rectangle(
        [pad_x, card_y0, w - pad_x, card_y1],
        radius=20,
        fill=(22, 34, 56, 228),
        outline=(0, 229, 160, 180),
        width=2,
    )
    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img)

    font_mono = load_font("JetBrainsMono-Medium.ttf", max(20, int(w * 0.016)))
    font_head = load_font("SpaceGrotesk-Bold.ttf", max(28, int(w * 0.026)))
    font_body = load_font("Inter-Regular.ttf", max(20, int(w * 0.018)))

    ist_now = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y · %H:%M IST")
    exchange = filing.get("exchange", "NSE/BSE")
    symbol = filing.get("symbol", "FILING")
    category = filing.get("category", "VERIFIED")
    headline = filing.get("headline", "Verified corporate disclosure published.")
    cta = filing.get("url", "vswamin.github.io/india-brief-site")

    # Badge row
    draw.text((pad_x + 28, card_y0 + 20), f"{exchange} · {symbol}", fill=EMERALD, font=font_mono)
    draw.text((w - pad_x - 28, card_y0 + 20), f"{category} · {ist_now}", fill=AMBER, font=font_mono, anchor="ra")

    # Headline
    lines = wrap_lines(draw, headline, font_head, w - (pad_x * 2) - 56)[:2]
    y_cursor = card_y0 + 58
    for line in lines:
        draw.text((pad_x + 28, y_cursor), line, fill=TEXT_WHITE, font=font_head)
        y_cursor += int(font_head.size * 1.2)

    # Footer CTA
    draw.text((pad_x + 28, card_y1 - 42), cta, fill=TEXT_MUTED, font=font_body)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{channel}_poster.png"
    img.convert("RGB").save(out_path, "PNG", optimize=True)
    return out_path


def main() -> None:
    payload_raw = os.environ.get("LATEST_FILING_JSON", "")
    if payload_raw:
        filing = json.loads(payload_raw)
    else:
        filing = {
            "exchange": "NSE",
            "symbol": "RELIANCE",
            "category": "VERIFIED",
            "headline": "Board outcome & corporate action summary synced.",
            "url": "vswamin.github.io/india-brief-site",
        }

    outputs = [render_channel(ch, filing) for ch in SPECS]
    print("Rendered posters:", ", ".join(str(p.relative_to(ROOT)) for p in outputs))


if __name__ == "__main__":
    main()
