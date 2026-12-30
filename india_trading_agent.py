import io
import json
import os
import random
import time
from datetime import datetime, timedelta, timezone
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
TELEGRAM_CHANNELS_JSON = os.getenv("TELEGRAM_CHANNELS_JSON", "").strip()
TELEGRAM_FREE_CHANNELS_JSON = os.getenv("TELEGRAM_FREE_CHANNELS_JSON", "").strip()
TELEGRAM_PAID_CHANNELS_JSON = os.getenv("TELEGRAM_PAID_CHANNELS_JSON", "").strip()

FREE_FILING_LIMIT = int(os.getenv("FREE_FILING_LIMIT", "2"))
SEEN_FILE = "seen_filings.json"

# High-impact corporate keywords to filter out routine noise
HIGH_IMPACT_KEYWORDS = [
    "order", "contract", "award", "acquisition", "merger", "demerger",
    "buyback", "bonus", "split", "dividend", "rights issue", "qip",
    "resignation", "auditor", "cfo", "ceo", "usfda", "sebi", "penalty",
    "results", "financial results", "plant", "shutdown", "joint venture",
    # Added for L1 bids, consortiums & bank fundraising:
    "l1", "bidder", "consortium", "tender", "fund raising", "fundraising",
    "stake sale", "preferential", "open offer",
]

LANGUAGE_NAMES = {
    "en": "English",
    "ta": "Tamil",
    "hi": "Hindi",
    "te": "Telugu",
}

_TRANSLATION_CACHE: dict[tuple[str, str], str] = {}

BRIEF_EDITORIAL_RULES = """
Follow these editorial rules strictly:
1. Write the facts and trade levels once in English, then translate into Tamil. Do not change numbers, signs, or certainty during translation.
2. Use short sentences and everyday words.
3. Every price, index level, or percentage move needs a source and timestamp (IST).
4. If a price, level, or news item cannot be verified, omit it completely. Never guess or backfill.
5. Use only news from the last 24 hours.
6. If run after market close, title it "Closing Brief" (and "சந்தை முடிவு சுருக்கம்" in Tamil) and use official closing prices.
7. State a cause for a price move only if a cited source in the input supports it.
8. For mergers, always report:
   - Swap ratio
   - New shares issued
   - Dilution %
   - Promoter holding before and after
   - Whether the target is already consolidated
   (If any field is not disclosed in the cited source, write "Not disclosed" instead of guessing.)
9. Clearly state if the event was announced earlier (e.g., an update, revision, or board approval of a prior announcement).
10. Give a confidence score only when paired with explicit reasons FOR and reasons AGAINST. If both sides aren't supported by the inputs, omit the score.
"""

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
# 1. MULTI-LANGUAGE & TIERED DELIVERY HELPER
# ---------------------------------------------------------
def _parse_channel_map(raw: str, label: str) -> dict[str, str]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return {}
        return {str(k).lower(): str(v) for k, v in parsed.items() if v}
    except Exception as e:
        print(f"[{label} JSON Error]: {e}")
        return {}


def get_telegram_targets(tier: str = "paid") -> dict[str, str]:
    free_map = _parse_channel_map(TELEGRAM_FREE_CHANNELS_JSON, "FREE_CHANNELS")
    paid_map = _parse_channel_map(TELEGRAM_PAID_CHANNELS_JSON, "PAID_CHANNELS")
    legacy_map = _parse_channel_map(TELEGRAM_CHANNELS_JSON, "LEGACY_CHANNELS")

    if tier == "free" and free_map:
        return free_map
    if tier == "paid" and paid_map:
        return paid_map
    if legacy_map:
        return legacy_map
    if TELEGRAM_CHAT_ID:
        return {"en": str(TELEGRAM_CHAT_ID)}
    return paid_map or free_map


def translate_for_channel(text: str, lang_code: str) -> str:
    if lang_code == "en" or not text.strip():
        return text

    cache_key = (lang_code, text)
    if cache_key in _TRANSLATION_CACHE:
        return _TRANSLATION_CACHE[cache_key]

    lang_name = LANGUAGE_NAMES.get(lang_code, lang_code)
    prompt = f"""
    Translate the Indian stock market alert below into natural, clear {lang_name} for retail traders.
    Rules:
    - Keep stock tickers, index names (^NSEI, CL=F, GC=F, INR=X), numbers, dates, percentages, and ₹ amounts unchanged.
    - Keep the exact structure and labels (Ticker / Sector, Bias, IF, THEN, UNLESS, Verdict, Confidence Score).
    - Do not add extra commentary or disclaimers beyond the source text.

    Text:
    {text}
    """
    try:
        resp = generate_with_retry(prompt)
        translated = (resp.text or text).strip()
        _TRANSLATION_CACHE[cache_key] = translated
        return translated
    except Exception as e:
        print(f"[Translation Error ({lang_code})]: {e}")
        return text


def _post_telegram_message(chat_id: str, title: str, body: str, lang_code: str, tier: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    tier_tag = tier.upper()
    localized_title = title if lang_code == "en" else f"{title} [{lang_code.upper()}]"
    md_message = f"*{localized_title}* ({tier_tag})\n\n{body}"[:4000]
    payload = {
        "chat_id": chat_id,
        "text": md_message,
        "parse_mode": "Markdown",
    }
    resp = requests.post(url, json=payload, timeout=10)
    if resp.ok:
        print(f"[Telegram {tier}/{lang_code} OK]: sent to {chat_id}")
        return

    print(f"[Telegram {tier}/{lang_code} MD {resp.status_code}]: {resp.text[:200]}")
    fallback = {
        "chat_id": chat_id,
        "text": f"{localized_title} ({tier_tag})\n\n{body}"[:4000],
    }
    resp2 = requests.post(url, json=fallback, timeout=10)
    print(f"[Telegram {tier}/{lang_code} Plain {resp2.status_code}]: {resp2.text[:200]}")


def send_tier_alert(
    title: str,
    body: str,
    tier: str = "paid",
    languages: list[str] | None = None,
):
    targets = get_telegram_targets(tier=tier)
    print("\n" + "=" * 60)
    print(f"[{tier.upper()}] {title}\n" + "-" * 60)
    print(body)
    print("=" * 60 + "\n")

    if not TELEGRAM_TOKEN or not targets:
        print(f"[Telegram {tier} Skipped]: Missing token or target chat IDs.")
        return

    allowed_langs = {code.lower() for code in languages} if languages else None
    for lang_code, chat_id in targets.items():
        if allowed_langs is not None and lang_code not in allowed_langs:
            continue
        localized_body = translate_for_channel(body, lang_code)
        try:
            _post_telegram_message(chat_id, title, localized_body, lang_code, tier)
        except Exception as e:
            print(f"[Telegram Error ({tier}/{lang_code})]: {e}")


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
        "NSE BSE stocks to watch L1 bidder dividend fundraising",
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
        "Sensex": "^BSESN",
        "Bank Nifty": "^NSEBANK",
        "India VIX": "^INDIAVIX",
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


def save_morning_brief_tamil(english_brief: str) -> None:
    """Saves a concise Tamil copy for scripts/render_posters_ta.py macro."""
    if not english_brief.strip():
        return
    os.makedirs("out", exist_ok=True)
    # Reuses _TRANSLATION_CACHE if 'ta' was already translated for Telegram
    tamil_text = translate_for_channel(english_brief, "ta")
    with open("out/morning_brief_ta.txt", "w", encoding="utf-8") as f:
        f.write(tamil_text.strip())
    print("[Morning Brief] Saved out/morning_brief_ta.txt")


def run_morning_macro_brief():
    """Loop A: Runs at ~8:00 AM IST to synthesize overnight macro + sectors."""
    news_text = fetch_global_news()
    market_text = fetch_macro_indicators()

    ist_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    is_after_close = (ist_now.hour, ist_now.minute) >= (15, 30)
    brief_mode_note = (
        'Title it "Closing Brief" (and "சந்தை முடிவு சுருக்கம்" in Tamil) using official closing prices.'
        if is_after_close
        else 'Title it "Morning Brief" (and "காலை சந்தை சுருக்கம்" in Tamil).'
    )

    prompt = f"""
    You are an Indian equity market research assistant. Synthesize the overnight macro snapshot and news below:

    Current IST Time: {ist_now.strftime("%Y-%m-%d %H:%M IST")}
    Session Rule: {brief_mode_note}

    {BRIEF_EDITORIAL_RULES}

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
    full_brief = response.text or ""

    send_tier_alert("🌅 MORNING MACRO & SECTOR BRIEF (NSE/BSE)", full_brief, tier="paid")

    preview = full_brief[:1000].rstrip()
    free_body = (
        f"{preview}\n\n"
        "🔒 Full conditional trade plans & real-time filing alerts are in Pro."
    )
    send_tier_alert("🌅 MORNING MACRO PREVIEW (NSE/BSE)", free_body, tier="free")

    # 1. Save Tamil text for morning poster rendering (scripts/render_posters_ta.py macro)
    try:
        save_morning_brief_tamil(full_brief)
    except Exception as e:
        print(f"[Tamil Brief Save Error]: {e}")

    # 2. Log directional calls for 4:00 PM IST EOD retrospection
    try:
        from scripts.prediction_logger import extract_and_log_predictions
        extract_and_log_predictions(full_brief)
    except Exception as e:
        print(f"[Prediction Logger Error]: {e}")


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
        json.dump(list(seen)[-500:], f)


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
        return text[:6000]
    except Exception as e:
        return f"[Could not extract PDF: {e}]"


def analyze_corporate_filing(
    company: str,
    symbol: str,
    headline: str,
    pdf_text: str,
    allow_free_preview: bool = False,
):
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
    if "[NEUTRAL / NOISE]" in text:
        return False

    send_tier_alert(f"📢 FILING ALERT: {symbol} ({company})", text, tier="paid")
    if allow_free_preview:
        free_text = (
            f"Company: {company} ({symbol})\n"
            f"Headline: {headline}\n\n"
            "🔒 Full impact checklist & IF/THEN/UNLESS plan are in Pro."
        )
        send_tier_alert(f"📢 FILING PREVIEW: {symbol}", free_text, tier="free")
    return True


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

    free_sent = 0
    for item in filings:
        filing_id = str(item.get("NEWSID", ""))
        if not filing_id or filing_id in seen:
            continue

        seen.add(filing_id)
        headline = item.get("HEADLINE", "") or item.get("NEWSSUB", "")
        headline_lower = headline.lower()

        if not any(kw in headline_lower for kw in HIGH_IMPACT_KEYWORDS):
            continue

        company = item.get("SLONGNAME", "Unknown")
        scrip_code = item.get("SCRIP_CD", "")
        pdf_name = item.get("ATTACHMENTNAME", "")
        pdf_text = ""

        if pdf_name:
            pdf_url = f"https://www.bseindia.com/xml-data/corpfiling/AttachLive/{pdf_name}"
            pdf_text = extract_pdf_text(pdf_url)

        allow_free = free_sent < FREE_FILING_LIMIT
        sent = analyze_corporate_filing(
            company, str(scrip_code), headline, pdf_text, allow_free_preview=allow_free
        )
        if sent and allow_free:
            free_sent += 1
        time.sleep(2)

    save_seen_filings(seen)


# ---------------------------------------------------------
# 4. MAIN EXECUTION
# ---------------------------------------------------------
if __name__ == "__main__":
    import sys

    mode = sys.argv[1] if len(sys.argv) > 1 else "all"

    if mode in ("macro", "all"):
        run_morning_macro_brief()
from datetime import timezone, timedelta

ist_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
is_after_close = (ist_now.hour, ist_now.minute) >= (15, 30)
brief_mode_note = (
    'Title it "Closing Brief" (and "சந்தை முடிவு சுருக்கம்" in Tamil) using official closing prices.'
    if is_after_close
    else 'Title it "Morning Brief" (and "காலை சந்தை சுருக்கம்" in Tamil).'
)

prompt = f"""
You are an Indian equity market research assistant. Synthesize the overnight macro snapshot and news below:

Current IST Time: {ist_now.strftime("%Y-%m-%d %H:%M IST")}
Session Rule: {brief_mode_note}

{BRIEF_EDITORIAL_RULES}

Market Indicators:
{market_text}

Global & India Headlines:
{news_text}
...
    if mode in ("filings", "all"):
        run_filing_watcher()
