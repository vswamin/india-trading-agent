import os
import time
import requests

USER_ID = os.environ["THREADS_USER_ID"]
TOKEN = os.environ["THREADS_ACCESS_TOKEN"]
IMAGE_URL = os.environ.get(
    "THREADS_IMAGE_URL",
    "https://raw.githubusercontent.com/vswamin/india-trading-agent/main/out/posters/threads_poster.png",
)
TEXT = os.environ.get(
    "THREADS_POST_TEXT",
    "India Market Brief & NSE/BSE filing alert update.\n\nDetails: https://vswamin.github.io/india-brief-site/",
)

BASE = "https://graph.threads.net/v1.0"

def main():
    # Step 1: Create image media container
    c_resp = requests.post(
        f"{BASE}/{USER_ID}/threads",
        data={
            "media_type": "IMAGE",
            "image_url": IMAGE_URL,
            "text": TEXT,
            "access_token": TOKEN,
        },
        timeout=30,
    )
    c_resp.raise_for_status()
    creation_id = c_resp.json()["id"]
    print(f"Created Threads container: {creation_id}")

    # Wait for Meta to process the public image URL
    time.sleep(30)

    # Step 2: Publish container
    p_resp = requests.post(
        f"{BASE}/{USER_ID}/threads_publish",
        data={
            "creation_id": creation_id,
            "access_token": TOKEN,
        },
        timeout=30,
    )
    p_resp.raise_for_status()
    print("Published to Threads:", p_resp.json())

if __name__ == "__main__":
    main()
