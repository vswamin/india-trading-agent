import json
import os
from datetime import datetime, timezone
import yfinance as yf
from google import genai

LOG_FILE = "predictions_log.json"
NEUTRAL_BAND_PCT = 0.3  # Moves within ±0.3% count as flat/neutral
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()


def load_log() -> list[dict]:
    if not os.path.isfile(LOG_FILE):
        return []
    with open(LOG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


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

    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = (
        "Translate this Indian stock market end-of-day retrospection recap into clear, "
        "natural Tamil suitable for Telegram, Instagram, and Threads. "
        "Keep stock ticker symbols (like RELIANCE.NS, ^NSEI), percentages, dates, and numbers in English/digits. "
        "Use natural Tamil headings (e.g., இன்றைய சந்தை மீளாய்வு, சரியாக நடந்தவை, தவறியவை, மாற்றமில்லாதவை).\n\n"
        f"{english_recap}"
    )
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    return response.text.strip()


def main() -> None:
    os.makedirs("out", exist_ok=True)
    entries = load_log()
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    pending = [e for e in entries if e.get("status") == "PENDING" and e.get("date") <= today_str]

    if not pending:
        print("No pending predictions to evaluate.")
        return

    hits, misses, flats = [], [], []

    for item in pending:
        symbol = item["symbol"]
        baseline = float(item["baseline_price"])
        try:
            hist = yf.Ticker(symbol).history(period="2d")
            if hist.empty:
                continue
            close_price = float(hist["Close"].iloc[-1])
            pct_change = round(((close_price - baseline) / baseline) * 100, 2)
            outcome = grade_prediction(item["bias"], pct_change)

            item["actual_close"] = round(close_price, 2)
            item["pct_change"] = pct_change
            item["status"] = outcome

            line = f"{symbol}: Predicted {item['bias']} | Actual {pct_change:+.2f}% ({item['thesis']})"
            if outcome == "ALIGNED":
                hits.append(line)
            elif outcome == "MISSED":
                misses.append(line)
            else:
                flats.append(line)
        except Exception as exc:
            print(f"Error fetching {symbol}: {exc}")

    save_log(entries)

    total = len(hits) + len(misses)
    hit_rate = f"{(len(hits) / total * 100):.0f}%" if total else "N/A"

    recap_lines = [
        f"EOD Retrospection ({today_str})",
        f"Hit rate: {len(hits)}/{total} ({hit_rate})",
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
