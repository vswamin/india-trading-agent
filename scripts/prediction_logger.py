import json
import os
import re
from datetime import datetime, timezone
import yfinance as yf
from google import genai

LOG_FILE = "predictions_log.json"
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()


def load_log() -> list[dict]:
    if not os.path.isfile(LOG_FILE):
        return []
    with open(LOG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_log(entries: list[dict]) -> None:
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)


def _extract_json_array(raw_text: str) -> list[dict]:
    match = re.search(r"\[[\s\S]*\]", raw_text)
    if not match:
        return []
    try:
        data = json.loads(match.group(0))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _baseline_price(symbol: str) -> float | None:
    try:
        hist = yf.Ticker(symbol).history(period="5d")
        if hist.empty:
            return None
        return float(hist["Close"].iloc[-1])
    except Exception as exc:
        print(f"[prediction_logger] Failed baseline lookup for {symbol}: {exc}")
        return None


def extract_and_log_predictions(brief_text: str, run_date: str | None = None) -> int:
    """Parse directional stock/index calls from the morning brief and append to predictions_log.json."""
    if not brief_text.strip() or not GEMINI_API_KEY:
        return 0

    date_str = run_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    client = genai.Client(api_key=GEMINI_API_KEY)

    prompt = (
        "Extract ONLY explicit directional stock or Indian index calls from the morning market brief below.\n"
        "Return a JSON array (no markdown outside JSON) with up to 8 items:\n"
        '[{"symbol": "RELIANCE.NS", "bias": "BULLISH|BEARISH|NEUTRAL", "thesis": "short 1-line reason"}]\n'
        "Rules:\n"
        "- Use Yahoo Finance NSE/index tickers where possible (e.g., ^NSEI, ^NSEBANK, TCS.NS, HDFCBANK.NS).\n"
        "- Skip tickers with no directional bias.\n\n"
        f"BRIEF:\n{brief_text}"
    )

    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    items = _extract_json_array(resp.text or "")
    if not items:
        print("[prediction_logger] No directional calls extracted.")
        return 0

    entries = load_log()
    existing_keys = {(e.get("date"), e.get("symbol")) for e in entries}
    added = 0

    for item in items:
        symbol = str(item.get("symbol", "")).strip().upper()
        bias = str(item.get("bias", "")).strip().upper()
        thesis = str(item.get("thesis", "")).strip()

        if not symbol or bias not in {"BULLISH", "BEARISH", "NEUTRAL"}:
            continue
        if (date_str, symbol) in existing_keys:
            continue

        baseline = _baseline_price(symbol)
        if baseline is None or baseline <= 0:
            continue

        entries.append(
            {
                "date": date_str,
                "symbol": symbol,
                "baseline_price": round(baseline, 2),
                "bias": bias,
                "thesis": thesis[:180],
                "status": "PENDING",
                "logged_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        )
        existing_keys.add((date_str, symbol))
        added += 1

    if added:
        save_log(entries)
    print(f"[prediction_logger] Logged {added} new predictions for {date_str}.")
    return added
