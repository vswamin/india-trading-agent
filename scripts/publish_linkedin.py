import os
import time
import requests

ACCESS_TOKEN = os.environ["LINKEDIN_ACCESS_TOKEN"].strip()
ORG_URN = os.environ["LINKEDIN_ORG_URN"].strip()  # e.g. urn:li:organization:1234567
IMAGE_PATH = os.environ.get("LINKEDIN_IMAGE_PATH", "out/posters/linkedin_poster.png").strip()
POST_TEXT = os.environ.get(
    "LINKEDIN_POST_TEXT",
    "India Market Brief & NSE/BSE filing alert update.\n\n"
    "Full brief: https://vswamin.github.io/india-brief-site/\n\n"
    "#IndianStockMarket #NSE #BSE #Nifty50 #StockMarketIndia",
)

# Use YYYYMM format (update periodically; LinkedIn sunsets versions after ~1 year)
LINKEDIN_VERSION = os.environ.get("LINKEDIN_VERSION", "202611").strip()

BASE_URL = "https://api.linkedin.com/rest"
API_HEADERS = {
    "Authorization": f"Bearer {ACCESS_TOKEN}",
    "LinkedIn-Version": LINKEDIN_VERSION,
    "X-Restli-Protocol-Version": "2.0.0",
    "Content-Type": "application/json",
}


def _raise_with_body(resp: requests.Response, label: str) -> None:
    if not resp.ok:
        print(f"{label} error: {resp.status_code} {resp.text}")
        resp.raise_for_status()


def initialize_image_upload(owner_urn: str) -> tuple[str, str]:
    resp = requests.post(
        f"{BASE_URL}/images?action=initializeUpload",
        headers=API_HEADERS,
        json={"initializeUploadRequest": {"owner": owner_urn}},
        timeout=30,
    )
    _raise_with_body(resp, "LinkedIn initializeUpload")
    value = resp.json()["value"]
    return value["uploadUrl"], value["image"]


def upload_image_binary(upload_url: str, image_path: str) -> None:
    with open(image_path, "rb") as f:
        image_bytes = f.read()

    # Upload binary directly to the signed uploadUrl
    resp = requests.put(
        upload_url,
        headers={
            "Authorization": f"Bearer {ACCESS_TOKEN}",
            "Content-Type": "application/octet-stream",
        },
        data=image_bytes,
        timeout=60,
    )
    _raise_with_body(resp, "LinkedIn image binary upload")


def wait_for_image_available(image_urn: str, timeout_s: int = 60) -> None:
    encoded_urn = requests.utils.quote(image_urn, safe="")
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = requests.get(
            f"{BASE_URL}/images/{encoded_urn}",
            headers=API_HEADERS,
            timeout=30,
        )
        _raise_with_body(resp, "LinkedIn image status check")
        status = resp.json().get("status")
        if status == "AVAILABLE":
            return
        if status == "PROCESSING_FAILED":
            raise RuntimeError(f"LinkedIn image processing failed: {resp.text}")
        time.sleep(3)
    raise TimeoutError(f"LinkedIn image {image_urn} not AVAILABLE after {timeout_s}s")


def create_organization_post(author_urn: str, text: str, image_urn: str) -> str:
    payload = {
        "author": author_urn,
        "commentary":
