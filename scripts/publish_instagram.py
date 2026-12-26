import os
import time
import requests

IG_USER_ID = os.environ["IG_USER_ID"].strip()
TOKEN = os.environ["IG_ACCESS_TOKEN"].strip()
IMAGE_URL = os.environ.get(
    "IG_IMAGE_URL",
    "https://raw.githubusercontent.com/vswamin/india-trading-agent/main/out/posters/instagram_poster.jpg",
).strip()
CAPTION = os.environ.get(
    "IG_POST_CAPTION",
    "India Market Brief & NSE/BSE filing alert update.\n\n"
    "Full brief: https://vswamin.github.io/india-brief-site/\n\n"
    "#IndianStockMarket #NSE #BSE #Nifty50 #StockMarketIndia",
)

BASE = "https://graph.facebook.com/v22.0"


def _raise_with_body(resp: requests.Response, label: str) -> None:
    if not resp.ok:
        print(f"{label} error: {resp.status_code} {resp.text}")
        resp.raise_for_status()


def wait_for_container(creation_id: str, timeout_s: int = 90) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = requests.get(
            f"{BASE}/{creation_id}",
            params={"fields": "status_code,status", "access_token": TOKEN},
            timeout=30,
        )
        _raise_with_body(resp, "Instagram status check")
        payload = resp.json()
        status = payload.get("status_code")
        if status == "FINISHED":
            return
        if status == "ERROR":
            raise RuntimeError(f"Instagram container failed: {payload}")
        time.sleep(5)
    raise TimeoutError(f"Instagram container {creation_id} not ready after {timeout_s}s")


def main() -> None:
    if not IG_USER_ID or not TOKEN:
        raise ValueError("IG_USER_ID and IG_ACCESS_TOKEN must both be non-empty.")

    # Step 1: Create media container
    c_resp = requests.post(
        f"{BASE}/{IG_USER_ID}/media",
        data={
            "image_url": IMAGE_URL,
            "caption": CAPTION,
            "access_token": TOKEN,
        },
        timeout=30,
    )
    _raise_with_body(c_resp, "Instagram create container")
    creation_id = c_resp.json()["id"]
    print(f"Created Instagram container: {creation_id}")

    time.sleep(10)
    wait_for_container(creation_id)

    # Step 2: Publish container
    p_resp = requests.post(
        f"{BASE}/{IG_USER_ID}/media_publish",
        data={
            "creation_id": creation_id,
            "access_token": TOKEN,
        },
        timeout=30,
    )
    _raise_with_body(p_resp, "Instagram publish")
    print("Published to Instagram:", p_resp.json())


if __name__ == "__main__":
    main()
