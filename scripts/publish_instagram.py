import os
import time
import requests

IG_USER_ID = os.environ["IG_USER_ID"]
TOKEN = os.environ["IG_ACCESS_TOKEN"]
IMAGE_URL = os.environ.get(
    "IG_IMAGE_URL",
    "https://raw.githubusercontent.com/vswamin/india-trading-agent/main/out/posters/instagram_poster.jpg",
)
CAPTION = os.environ.get(
    "IG_POST_CAPTION",
    "India Market Brief & NSE/BSE filing alert update.\n\n"
    "Full brief: https://vswamin.github.io/india-brief-site/\n\n"
    "#IndianStockMarket #NSE #BSE #Nifty50 #StockMarketIndia",
)

BASE = "https://graph.facebook.com/v22.0"

def main():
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
    c_resp.raise_for_status()
    creation_id = c_resp.json()["id"]
    print(f"Created Instagram container: {creation_id}")

    # Wait for Meta to fetch and process the JPEG
    time.sleep(20)

    # Step 2: Publish container
    p_resp = requests.post(
        f"{BASE}/{IG_USER_ID}/media_publish",
        data={
            "creation_id": creation_id,
            "access_token": TOKEN,
        },
        timeout=30,
    )
    p_resp.raise_for_status()
    print("Published to Instagram:", p_resp.json())

if __name__ == "__main__":
    main()
