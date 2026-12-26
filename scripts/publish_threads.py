import os
import time
import requests

USER_ID = os.environ["THREADS_USER_ID"].strip()
TOKEN = os.environ["THREADS_ACCESS_TOKEN"].strip()
IMAGE_URL = os.environ.get(
    "THREADS_IMAGE_URL",
    "https://raw.githubusercontent.com/vswamin/india-trading-agent/main/out/posters/threads_poster.png",
).strip()
TEXT = os.environ.get(
    "THREADS_POST_TEXT",
    "India Market Brief & NSE/BSE filing alert update.\n\nDetails: https://vswamin.github.io/india-brief-site/",
)

BASE = "https://graph.threads.net/v1.0"


def _raise_with_body(resp: requests.Response, label: str) -> None:
    if not resp.ok:
        print(f"{label} error: {resp.status_code} {resp.text}")
        resp.raise_for_status()


def wait_for_container(creation_id: str, timeout_s: int = 90) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = requests.get(
            f"{BASE}/{creation_id}",
            params={"fields": "status,error_message", "access_token": TOKEN},
            timeout=30,
        )
        _raise_with_body(resp, "Threads status check")
        payload = resp.json()
        status = payload.get("status")
        if status == "FINISHED":
            return
        if status == "ERROR":
            raise RuntimeError(f"Threads container failed: {payload}")
        time.sleep(5)
    raise TimeoutError(f"Threads container {creation_id} not ready after {timeout_s}s")


def main() -> None:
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
    _raise_with_body(c_resp, "Threads create container")
    creation_id = c_resp.json()["id"]
    print(f"Created Threads container: {creation_id}")

    time.sleep(10)
    wait_for_container(creation_id)

    p_resp = requests.post(
        f"{BASE}/{USER_ID}/threads_publish",
        data={
            "creation_id": creation_id,
            "access_token": TOKEN,
        },
        timeout=30,
    )
    _raise_with_body(p_resp, "Threads publish")
    print("Published to Threads:", p_resp.json())


if __name__ == "__main__":
    main()
