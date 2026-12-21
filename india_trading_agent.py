import io
import json
import os
import random
import time
from datetime import datetime

import feedparser
import requests
import yfinance as yf
from dotenv import load_dotenv
from google import genai
from google.genai import errors
from pypdf import PdfReader

load_dotenv()

# Initialize Gemini Client
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
PRIMARY_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
FALLBACK_MODELS = ("gemini-2.5-flash", "gemini-2.5-flash-lite")

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
SEEN_FILE = "seen_filings.json"

# High-impact corporate keywords to filter out routine noise
HIGH_IMPACT_KEYWORDS = [
    "order", "contract", "award", "acquisition", "merger", "demerger",
    "buyback", "bonus", "split", "dividend", "rights issue", "qip",
    "resignation", "auditor", "cfo", "ceo", "usfda", "sebi", "penalty",
    "results", "financial results", "plant", "shutdown", "joint venture",
]


def generate_with_retry(
    prompt: str,
    models: tuple[str, ...] | None = None,
    max_attempts_per_model: int = 3,
    base_delay: float = 5.0,
    config=None,
):
    model_chain = models or tuple(
        dict.fromkeys([PRIMARY_MODEL, *FALLBACK_MODELS])
    )
    last_err = None

    for model in model_chain:
        for attempt in range(1, max_attempts_per_model + 1):
            try:
                kwargs = {"model": model, "contents": prompt}
                if config is not None:
                    kwargs["config"] = config
                return client.models.generate_content(**kwargs)
            except errors.APIError as e:
                last_err = e
                code = getattr(e, "code", None)
                if code in (429, 500, 502, 503, 504) and attempt < max_attempts_per_model:
                    sleep_for = base_delay * (2 ** (attempt - 1)) + random.uniform(0, 2)
                    print(
                        f"[Gemini {code}] {model} attempt {attempt} failed; "
                        f"retrying in {sleep_for:.1f}s..."
                    )
                    time.sleep(sleep_for)
                    continue
                break
        print(f"Switching from {model} to next fallback model...")

    raise last_err


# ---------------------------------------------------------
# 1. DELIVERY HELPER (Console + Optional Telegram)
# ---------------------------------------------------------
def send_alert(title: str, body: str):
    message = f"*{title}*\n\n{body}"
    print("\n" + "=" * 60)
    print(f"{title}\n" + "-" * 60)
    print(body)
    print("=" * 60 + "\n")

    if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": message[:4000],  # Telegram 4096 char limit
            "parse_mode": "Markdown",
        }
        try:
            resp = requests.post(url, json=payload, timeout=10)
            if not resp.ok:
                # Retry without Markdown if formatting causes a 400 parse error
                payload.pop("parse_mode", None)
                payload["text"] = f"{title}\n\n{body}"[:4000]
                requests.post(url, json=payload, timeout=10)
        except Exception as e:
            print(f"[Telegram Error]: {e}")


# ---------------------------------------------------------
# 2. MACRO, WAR, TRADE & CALAMITY AGENT
# ---------------------------------------------------------
def fetch_global_news() -> str:
    """Pulls latest geopolitics, trade/tariffs, India macro, and calamity news via free Google News RSS."""
    queries = [
        "war OR geopolitical conflict OR sanctions oil market",
        "India import export tariff trade policy",
        "India cyclone OR drought OR monsoon OR earthquake",
        "RBI Federal Reserve interest rate India economy",
    ]
    articles = []
    for q in queries:
        url = (
            f"https://news.google.com/rss/search?q={requests.utils.quote(q)}"
            "&hl=en-IN&gl=IN&ceid=IN:en"
        )
        feed = feedparser.parse(url)
        for entry in feed.entries[:4]:
            articles.append(f"- [{entry.published}] {entry.title}")
    return "\n".join(articles)


def fetch_macro_indicators() -> str:
    """Fetches Crude Oil, Gold, USD/INR, and Nifty 50 snapshot."""
    tickers = {
        "Nifty 50": "^NSEI",
        "Crude Oil (WTI)": "CL=F",
        "Gold": "GC=F",
        "USD/INR": "INR=X",
    }
    lines = []
    for name, sym in tickers.items():
        try:
            t = yf.Ticker(sym)
            hist = t.history(period="2d")
            if len(hist) >= 2:
                prev_close = hist["Close"].iloc[-2]
                last_close = hist["Close"].iloc[-1]
                pct = ((last_close - prev_close) / prev_close) * 100
                lines.append(f"- {name}: {last_close:.2f} ({pct:+.2f}%)")
            else:
                lines.append(f"- {name}: Data unavailable")
        except Exception:
            lines.append(f"- {name}: Data unavailable")
    return "\n".join(lines)


def run_morning_macro_brief():
    """Loop A: Runs at ~8:00 AM IST to synthesize overnight macro + sectors."""
    news_text = fetch_global_news()
    market_text = fetch_macro_indicators()

    prompt = f"""
    You are an Indian equity market research assistant. Synthesize the overnight macro snapshot and news below:

    Market Indicators:
    {market_text}

    Global & India Headlines:
    {news_text}

    For every stock or sector you mention, write a clear **Conditional Trade Plan** using this exact format:
- **Ticker / Sector:** [Name]
- **Bias:** [BULLISH WATCH / BEARISH WATCH / AVOID]
- **IF (Trigger):** What specific price action or news confirmation must happen first (e.g., holds above first 15-min high, crude stays below/above a level).
- **THEN (Action Idea):** What a trader would consider (e.g., look for breakout entry / avoid buying dip / tighten stop-loss).
- **UNLESS (Invalidation / Risk):** What condition cancels this idea immediately.

    Always keep conditions objective and remind the user to verify price levels on their broker chart before acting.
    """

    response = generate_with_retry(prompt)
    send_alert("🌅 MORNING MACRO & SECTOR BRIEF (NSE/BSE)", response.text or "")


# ---------------------------------------------------------
# 3. BSE/NSE CORPORATE ANNOUNCEMENTS AGENT
# ---------------------------------------------------------
def load_seen_filings() -> set:
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, "r") as f:
            return set(json.load(f))
    return set()


def save_seen_filings(seen: set):
    with open(SEEN_FILE, "w") as f:
        json.dump(list(seen)[-500:], f)  # Keep last 500 IDs


def extract_pdf_text(pdf_url: str, max_pages: int = 3) -> str:
    """Downloads and extracts text from the first few pages of a corporate filing PDF."""
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        r = requests.get(pdf_url, headers=headers, timeout=15)
        r.raise_for_status()
        reader = PdfReader(io.BytesIO(r.content))
        text = ""
        for page in reader.pages[:max_pages]:
            text += (page.extract_text() or "") + "\n"
        return text[:6000]  # Cap tokens for speed/cost
    except Exception as e:
        return f"[Could not extract PDF: {e}]"


def analyze_corporate_filing(company: str, symbol: str, headline: str, pdf_text: str):
    """Scores a single corporate announcement and outputs a conditional trade plan."""
    prompt = f"""
    Analyze this BSE/NSE Corporate Announcement for an Indian equity trader:
    Company: {company} ({symbol})
    Headline: {headline}
    Extracted PDF Text (first pages):
    {pdf_text}

    Apply a strict Impact Checklist:
1. **Fact vs. Fluff:** Is this a signed contract / board-approved decision / audited result, or just a vague MoU or related-party deal?
2. **Relative Size:** If it mentions a contract/order value in ₹ Cr, state the exact value and note whether it looks material.
3. **Verdict:** Output one of: [BULLISH] / [BEARISH] / [NEUTRAL / NOISE]
4. **Confidence Score:** 1 to 10
5. **Conditional Trade Plan:**
  - **IF (Trigger):** What price/volume or confirmation must happen first.
  - **THEN (Action Idea):** Potential buy/watch, sell/exit, or stay-away stance.
  - **UNLESS (Invalidation):** What cancels the setup (e.g., already gapped up >5-7%, or filing reversed).

    Keep it concise and objective. Do not guarantee profits.
    """
    response = generate_with_retry(prompt)
    text = response.text or ""
    if "[NEUTRAL / NOISE]" not in text:
        send_alert(f"📢 FILING ALERT: {symbol} ({company})", text)


def fetch_bse_announcements():
    """Fetches recent BSE corporate announcements (unofficial public endpoint)."""
    url = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": "https://www.bseindia.com/",
    }
    today_str = datetime.now().strftime("%Y%m%d")
    params = {
        "pageno": 1,
        "strCat": -1,
        "strPrevDate": today_str,
        "strScrip": "",
        "strSearch": "P",
        "strToDate": today_str,
        "strType": "C",
    }
    try:
        r = requests.get(url, headers=headers, params=params, timeout=15)
        data = r.json()
        return data.get("Table", [])
    except Exception as e:
        print(f"[BSE Fetch Error]: {e}")
        return []


def run_filing_watcher():
    """Loop B: Checks new filings, filters keywords, reads PDF, and scores."""
    seen = load_seen_filings()
    filings = fetch_bse_announcements()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Checked {len(filings)} BSE filings...")

    for item in filings:
        filing_id = str(item.get("NEWSID", ""))
        if not filing_id or filing_id in seen:
            continue

        seen.add(filing_id)
        headline = item.get("HEADLINE", "") or item.get("NEWSSUB", "")
        headline_lower = headline.lower()

        # Skip routine compliance noise
        if not any(kw in headline_lower for kw in HIGH_IMPACT_KEYWORDS):
            continue

        company = item.get("SLONGNAME", "Unknown")
        scrip_code = item.get("SCRIP_CD", "")
        pdf_name = item.get("ATTACHMENTNAME", "")
        pdf_text = ""

        if pdf_name:
            pdf_url = f"https://www.bseindia.com/xml-data/corpfiling/AttachLive/{pdf_name}"
            pdf_text = extract_pdf_text(pdf_url)

        analyze_corporate_filing(company, str(scrip_code), headline, pdf_text)
        time.sleep(2)  # Respect API rate limits

    save_seen_filings(seen)


# ---------------------------------------------------------
# 4. MAIN EXECUTION
# ---------------------------------------------------------
if __name__ == "__main__":
    import sys

    mode = sys.argv[1] if len(sys.argv) > 1 else "all"

    if mode in ("macro", "all"):
        run_morning_macro_brief()
    if mode in ("filings", "all"):
        run_filing_watcher()
