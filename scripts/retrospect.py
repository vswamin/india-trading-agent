import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo
import yfinance as yf
from google import genai

LOG_FILE = "predictions_log.json"
NEUTRAL_BAND_PCT = 0.3  # Moves within ±0.3% count as flat/neutral
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
IST = ZoneInfo("Asia/Kolkata")


def load_log() -> list[dict]:
    if not os.path.isfile(LOG_FILE):
        return []
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception as exc:
        print(f"[Log Load Warning] {LOG_FILE} unreadable ({exc}); starting empty.")
        return []


def save_log(entries: list[dict]) -> None:
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)


def grade_prediction(bias: str, pct_change: float) -> str:
    bias = bias.upper()
    if abs(pct_change) < NEUTRAL_BAND_PCT:
        return "FLAT"
    if (bias == "BULLISH" and pct_change >= NEUTRAL_BAND_PCT) or (
        bias == "BEARISH" and pct_change <= -NEUTRAL_BAND_PCT
    ):
        return "ALIGNED"
    if bias == "NEUTRAL":
        return "MISSED" if abs(pct_change) >= NEUTRAL_BAND_PCT else "ALIGNED"
    return "MISSED"


def translate_to_tamil(english_recap: str) -> str:
    if not GEMINI_API_KEY:
        return "GEMINI_API_KEY not set — Tamil recap skipped."

    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        prompt = (
            f"{RETRO_EDITORIAL_RULES}\n\n"
            "Translate the verified English recap below into natural, clear Tamil "
            "suitable for Telegram, Instagram, and Threads. "
            "Keep stock ticker symbols (like RELIANCE.NS, ^NSEI), percentages, dates, "
            "sources, timestamps, and numbers unchanged.\n\n"
            f"{english_recap}"
        )
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        tamil_text = (response.text or "").strip()
        return tamil_text or english_recap
    except Exception as exc:
        print(f"Tamil translation failed: {exc}")
        return english_recap
RETRO_EDITORIAL_RULES = """
You are generating the end-of-day retrospection for Indian equities.
Rules:
- State verified outcomes and trade levels once in English, then translate into Tamil.
- Do not alter numbers, direction, or certainty between English and Tamil.
- Keep sentences short and use everyday words.
- Attach a source and IST timestamp to every price or move.
- Omit any unverified price, prediction, or news item.
- Reference only events/news from the last 24 hours.
- Only attribute a price move to a cause if explicitly supported by a cited source.
"""

def main() -> None:
    os.makedirs("out", exist_ok=True)
    entries = load_log()
    today_str = datetime.now(IST).strftime("%Y-%m-%d")
    pending = [
        e for e in entries
        if e.get("status") == "PENDING" and str(e.get("date", "")) <= today_str
    ]

    if not pending:
        print("No pending predictions to evaluate.")
        return

    hits, misses, flats = [], [], []
    graded_any = False

    for item in pending:
        symbol = str(item.get("symbol", "")).strip()
        baseline = float(item.get("baseline_price") or 0)
        if not symbol or baseline <= 0:
            continue

        try:
            hist = yf.Ticker(symbol).history(period="5d")
            if hist.empty or "Close" not in hist:
                continue
            close_price = float(hist["Close"].dropna().iloc[-1])
            pct_change = round(((close_price - baseline) / baseline) * 100, 2)
            outcome = grade_prediction(str(item.get("bias", "")), pct_change)

            item["actual_close"] = round(close_price, 2)
            item["pct_change"] = pct_change
            item["status"] = outcome
            graded_any = True

            fetched_at = datetime.now(IST).strftime("%H:%M IST")
            thesis = item.get("thesis", "")
            line = (
                f"{symbol}: Predicted {item.get('bias')} | "
                f"Actual {pct_change:+.2f}% (close {close_price:.2f}, "
                f"source: yfinance, {today_str} {fetched_at}) ({thesis})"
            )
            if outcome == "ALIGNED":
                hits.append(line)
            elif outcome == "MISSED":
                misses.append(line)
            else:
                flats.append(line)
        except Exception as exc:
            print(f"Error fetching {symbol}: {exc}")

    if not graded_any:
        print("No predictions could be graded in this run.")
        return

    save_log(entries)

    total = len(hits) + len(misses)
    hit_rate = f"{(len(hits) / total * 100):.0f}%" if total else "N/A"

    recap_lines = [
        f"Closing Brief / EOD Retrospection ({today_str} IST)",
        f"Directional hit rate: {len(hits)}/{total} ({hit_rate}) | Flat excluded: {len(flats)}",
        "",
        "Went Good (Aligned):",
        *(f"- {x}" for x in hits or ["None"]),
        "",
        "Went Wrong (Missed):",
        *(f"- {x}" for x in misses or ["None"]),
        "",
        "Did Not Move (Flat):",
        *(f"- {x}" for x in flats or ["None"]),
    ]
    english_recap = "\n".join(recap_lines)
    tamil_recap = translate_to_tamil(english_recap)

    with open("out/retrospection_en.txt", "w", encoding="utf-8") as f:
        f.write(english_recap)

    with open("out/retrospection_ta.txt", "w", encoding="utf-8") as f:
        f.write(tamil_recap)

    print("=== ENGLISH ===\n" + english_recap)
    print("\n=== TAMIL ===\n" + tamil_recap)


if __name__ == "__main__":
    main()
