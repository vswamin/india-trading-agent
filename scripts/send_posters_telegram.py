import json
import os
from pathlib import Path
import requests

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
OUT_DIR = Path("out/posters")

POSTERS = [
    ("linkedin_poster.png", "LinkedIn (16:9)"),
    ("x_poster.png", "X (16:9)"),
    ("instagram_poster.png", "Instagram (1:1)"),
    ("threads_poster.png", "Threads (4:5)"),
]

def main():
    existing = [(OUT_DIR / fn, label) for fn, label in POSTERS if (OUT_DIR / fn).exists()]
    if not existing:
        raise FileNotFoundError(f"No rendered posters found in {OUT_DIR}")

    media = []
    files = {}
    for idx, (path, label) in enumerate(existing):
        attach_name = f"poster{idx}"
        files[attach_name] = open(path, "rb")
        item = {"type": "photo", "media": f"attach://{attach_name}"}
        if idx == 0:
            item["caption"] = (
                "India Trading Agent — Poster Preview\n"
                + ", ".join(lbl for _, lbl in existing)
                + "\nReply/approve before publishing to socials."
            )
        media.append(item)

    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMediaGroup",
            data={"chat_id": CHAT_ID, "media": json.dumps(media)},
            files=files,
            timeout=60,
        )
        resp.raise_for_status()
        print(f"Sent {len(existing)} posters to Telegram chat {CHAT_ID}.")
    finally:
        for f in files.values():
            f.close()

if __name__ == "__main__":
    main()
