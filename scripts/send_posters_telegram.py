import io
import json
import os
import time
from pathlib import Path
import requests
from PIL import Image
from requests.exceptions import RequestException

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
OUT_DIR = Path("out/posters")

POSTERS = [
    ("linkedin_poster.png", "LinkedIn (16:9)"),
    ("x_poster.png", "X (16:9)"),
    ("instagram_poster.png", "Instagram (1:1)"),
    ("threads_poster.png", "Threads (4:5)"),
]


def _encode_for_telegram(path: Path, max_dim: int = 1600, quality: int = 85) -> tuple[str, bytes]:
    """Returns (filename, jpeg_bytes) sized for fast Telegram uploads."""
    with Image.open(path) as img:
        img = img.convert("RGB")
        if max(img.size) > max_dim:
            img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        data = buf.getvalue()
        # If still > 2.5 MB, step down quality once
        if len(data) > 2_500_000:
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=70, optimize=True)
            data = buf.getvalue()
        return f"{path.stem}.jpg", data


def _send_individually(encoded: list[tuple[Path, str, str, bytes]], caption: str) -> None:
    url = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"
    for idx, (_, label, fname, data) in enumerate(encoded):
        payload = {"chat_id": CHAT_ID}
        if idx == 0:
            payload["caption"] = caption
        resp = requests.post(
            url,
            data=payload,
            files={"photo": (fname, data, "image/jpeg")},
            timeout=(15, 120),
        )
        resp.raise_for_status()
        print(f"[Telegram] Sent {label} via sendPhoto.")


def main():
    existing = [(OUT_DIR / fn, label) for fn, label in POSTERS if (OUT_DIR / fn).exists()]
    if not existing:
        raise FileNotFoundError(f"No rendered posters found in {OUT_DIR}")

    caption = (
        "India Trading Agent — Poster Preview\n"
        + ", ".join(lbl for _, lbl in existing)
        + "\nReply/approve before publishing to socials."
    )

    encoded = []
    for path, label in existing:
        fname, data = _encode_for_telegram(path)
        encoded.append((path, label, fname, data))
        print(f"[Telegram] Prepared {fname}: {len(data) / 1024:.1f} KB")

    media = []
    files = {}
    for idx, (_, _, fname, data) in enumerate(encoded):
        attach_name = f"poster{idx}"
        files[attach_name] = (fname, io.BytesIO(data), "image/jpeg")
        item = {"type": "photo", "media": f"attach://{attach_name}"}
        if idx == 0:
            item["caption"] = caption
        media.append(item)

    url = f"https://api.telegram.org/bot{TOKEN}/sendMediaGroup"
    last_err = None
    for attempt in range(1, 4):
        try:
            for buf_tuple in files.values():
                buf_tuple[1].seek(0)
            resp = requests.post(
                url,
                data={"chat_id": CHAT_ID, "media": json.dumps(media)},
                files=files,
                timeout=(15, 120),
            )
            resp.raise_for_status()
            print(f"Sent {len(existing)} posters to Telegram chat {CHAT_ID}.")
            return
        except RequestException as e:
            last_err = e
            print(f"[Telegram] sendMediaGroup attempt {attempt} failed: {e}")
            if attempt < 3:
                time.sleep(5 * attempt)

    print("[Telegram] Falling back to individual sendPhoto uploads...")
    try:
        _send_individually(encoded, caption)
    except RequestException:
        raise last_err


if __name__ == "__main__":
    main()
