import os
from pathlib import Path
import requests

IMAGE_PATH = Path("out/posters/x_poster.png")


def get_access_token() -> str:
    client_id = os.environ["X_CLIENT_ID"].strip()
    client_secret = os.environ["X_CLIENT_SECRET"].strip()
    refresh_token = os.environ["X_REFRESH_TOKEN"].strip()

    resp = requests.post(
        "https://api.x.com/2/oauth2/token",
        auth=(client_id, client_secret),
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    if not resp.ok:
        print("X token error:", resp.status_code, resp.text)
    resp.raise_for_status()
    return resp.json()["access_token"]


def upload_media(path: Path, access_token: str) -> str:
    headers = {"Authorization": f"Bearer {access_token}"}
    with open(path, "rb") as f:
        resp = requests.post(
            "https://api.x.com/2/media/upload",
            headers=headers,
            data={"media_category": "tweet_image", "media_type": "image/png"},
            files={"media": (path.name, f, "image/png")},
            timeout=60,
        )
    if not resp.ok:
        print("X media upload error:", resp.status_code, resp.text)
    resp.raise_for_status()
    payload = resp.json()
    media_id = (payload.get("data") or {}).get("id") or payload.get("media_id_string")
    if not media_id:
        raise RuntimeError(f"Could not find media_id in response: {payload}")
    return str(media_id)


def create_tweet(text: str, media_id: str, access_token: str) -> dict:
    resp = requests.post(
        "https://api.x.com/2/tweets",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json={"text": text, "media": {"media_ids": [media_id]}},
        timeout=30,
    )
    if not resp.ok:
        print("X tweet error:", resp.status_code, resp.text)
    resp.raise_for_status()
    return resp.json()


def main():
    if not IMAGE_PATH.exists():
        raise FileNotFoundError(f"Poster not found: {IMAGE_PATH}")

    text = os.environ.get(
        "X_POST_TEXT",
        "India Market Brief & NSE/BSE filing alert update.\n\nDetails: https://vswamin.github.io/india-brief-site/",
    )

    access_token = get_access_token()
    media_id = upload_media(IMAGE_PATH, access_token)
    result = create_tweet(text, media_id, access_token)
    print("Published to X:", result)


if __name__ == "__main__":
    main()
