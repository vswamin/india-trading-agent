import os
from pathlib import Path
import requests

IMAGE_PATH = Path("out/posters/linkedin_poster.png")
TOKEN = os.environ["LINKEDIN_ACCESS_TOKEN"].strip()
AUTHOR_URN = os.environ["LINKEDIN_ORG_URN"].strip()  # e.g., urn:li:organization:12345678

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "X-Restli-Protocol-Version": "2.0.0",
    "LinkedIn-Version": "202611",
}


def _raise_with_body(resp: requests.Response, label: str) -> None:
    if not resp.ok:
        print(f"{label} error: {resp.status_code} {resp.text}")
        resp.raise_for_status()


def initialize_image_upload() -> tuple[str, str]:
    resp = requests.post(
        "https://api.linkedin.com/rest/images?action=initializeUpload",
        headers={**HEADERS, "Content-Type": "application/json"},
        json={"initializeUploadRequest": {"owner": AUTHOR_URN}},
        timeout=30,
    )
    _raise_with_body(resp, "LinkedIn init upload")
    value = resp.json()["value"]
    return value["uploadUrl"], value["image"]


def upload_image(upload_url: str, path: Path) -> None:
    with open(path, "rb") as f:
        resp = requests.put(
            upload_url,
            headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "image/png"},
            data=f.read(),
            timeout=60,
        )
    _raise_with_body(resp, "LinkedIn image PUT")


def create_post(text: str, image_urn: str) -> dict:
    payload = {
        "author": AUTHOR_URN,
        "commentary": text,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "content": {
            "media": {
                "title": "India Market Brief",
                "id": image_urn,
            }
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    resp = requests.post(
        "https://api.linkedin.com/rest/posts",
        headers={**HEADERS, "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    _raise_with_body(resp, "LinkedIn create post")
    return {"status": resp.status_code, "post_id": resp.headers.get("x-restli-id")}


def main() -> None:
    if not IMAGE_PATH.exists():
        raise FileNotFoundError(f"Poster not found: {IMAGE_PATH}")

    text = os.environ.get(
        "LINKEDIN_POST_TEXT",
        "India Market Brief & NSE/BSE corporate filing update.\n\n"
        "Full macro brief & alerts: https://vswamin.github.io/india-brief-site/\n\n"
        "#IndianStockMarket #NSE #BSE #Nifty50 #EquityResearch",
    )

    upload_url, image_urn = initialize_image_upload()
    upload_image(upload_url, IMAGE_PATH)
    result = create_post(text, image_urn)
    print("Published to LinkedIn Company Page:", result)


if __name__ == "__main__":
    main()
