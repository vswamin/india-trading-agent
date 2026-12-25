import os
from pathlib import Path
import requests
from requests_oauthlib import OAuth1

IMAGE_PATH = Path("out/posters/x_poster.png")

AUTH = OAuth1(
    os.environ["X_API_KEY"],
    os.environ["X_API_SECRET"],
    os.environ["X_ACCESS_TOKEN"],
    os.environ["X_ACCESS_TOKEN_SECRET"],
)

def upload_media(path: Path) -> str:
    """Upload PNG to X API v2 media upload endpoint and return media ID."""
    with open(path, "rb") as f:
        resp = requests.post(
            "https://api.x.com/2/media/upload",
            auth=AUTH,
            data={"media_category": "tweet_image", "media_type": "image/png"},
            files={"media": (path.name, f, "image/png")},
            timeout=60,
        )
    resp.raise_for_status()
    payload = resp.json()
    # v2 returns data.id; fallback to media_id_string if present
    media_id = (payload.get("data") or {}).get("id") or payload.get("media_id_string")
    if not media_id:
        raise RuntimeError(f"Could not find media_id in response: {payload}")
    return str(media_id)

def create_tweet(text: str, media_id: str) -> dict:
    resp = requests.post(
        "https://api.x.com/2/tweets",
        auth=AUTH,
        json={"text": text, "media": {"media_ids": [media_id]}},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()

def main():
    if not IMAGE_PATH.exists():
        raise FileNotFoundError(f"Poster not found: {IMAGE_PATH}")

    text = os.environ.get(
        "X_POST_TEXT",
        "India Market Brief & NSE/BSE filing alert update.\n\nDetails: https://vswamin.github.io/india-brief-site/",
    )

    media_id = upload_media(IMAGE_PATH)
    result = create_tweet(text, media_id)
    print("Published to X:", result)

if __name__ == "__main__":
    main()
