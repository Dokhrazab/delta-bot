import os
import json
import requests
from datetime import datetime, timedelta, timezone
from google import genai

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

MODEL = "models/gemini-3.5-flash-lite"
GENERATION_CONFIG = {
    "max_output_tokens": 8192,
}

# ForexFactory's public weekly calendar feed (the website itself blocks scrapers)
FEED_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
CALENDAR_LINK = "https://www.forexfactory.com/calendar"

UB_TZ = timezone(timedelta(hours=8))  # Ulaanbaatar, no daylight saving
LOOKAHEAD_HOURS = 24  # post an explainer when the release is within the next 24h
LOOKBACK_HOURS = 1    # and still catch it if the hourly run was a bit late

SEEN_FILE = "seen.json"
DISCORD_LIMIT = 2000

# Which events we care about. ForexFactory calls NFP "Non-Farm Employment Change".
TOPICS = {
    "FOMC": {
        "keywords": ["FOMC", "Federal Funds Rate"],
        "about": "FOMC is the US Federal Reserve committee that meets about 8 times a year and decides the US interest rate (Federal Funds Rate). The statement and press conference explain why and hint at future rate moves.",
    },
    "CPI": {
        "keywords": ["CPI"],
        "about": "CPI (Consumer Price Index) measures how much the prices of everyday goods and services changed, i.e. inflation. m/m = change vs last month, y/y = change vs a year ago. Core CPI leaves out food and energy.",
    },
    "NFP": {
        "keywords": ["Non-Farm", "Unemployment Rate", "Average Hourly Earnings"],
        "about": "Non-Farm Payrolls (NFP) is the US jobs report, released the first Friday of the month: how many jobs the US economy added last month, plus the unemployment rate and wage growth.",
    },
}

client = genai.Client(api_key=GEMINI_API_KEY)

SYSTEM_PROMPT = """Чи бол арилжаа хийж үзээгүй, санхүүгийн суурь мэдлэггүй монгол хүмүүст дэлхийн эдийн засгийн чухал мэдээг маш энгийн хэлээр тайлбарладаг редактор.

Дүрэм:
1. Байгалийн монгол хэлээр, найрсаг, товч бич. Шууд үгчилж орчуулахгүй.
2. Мэргэжлийн нэр томьёо бүрийг (инфляц, бодлогын хүү, ажилгүйдлийн түвшин гэх мэт) нэг өгүүлбэрээр, өдөр тутмын жишээгээр тайлбарла.
3. Үнэ өснө/буурна гэж таамаглахгүй, "авах/зарах" гэж зөвлөхгүй. Зөвхөн тоо таамгаас өндөр/бага гарвал зах зээл ерөнхийдөө хэрхэн хариу үзүүлдгийг тайлбарла.
4. Өгөгдсөн цаг, таамаг (Forecast), өмнөх (Previous) тоог өөрчлөхгүй, зохиохгүй. Хоосон бол "тодорхойгүй" гэж бич.
5. Линк БИЧИХГҮЙ. Нийт 1500 тэмдэгтээс хэтрүүлэхгүй.
6. Доорх загварыг яг баримтал:

@everyone
<Эможи> <Товч гарчиг>

🕐 <Цаг, Улаанбаатарын цагаар>
📊 Таамаг: <...> | Өмнөх: <...>

Энэ юу вэ:
<Энгийн 2-3 өгүүлбэр, өдөр тутмын жишээтэй>

Яагаад чухал вэ:
<Тоо таамгаас өндөр эсвэл бага гарвал зах зээл ерөнхийдөө хэрхэн хариу үзүүлдэг>"""


def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(seen[-500:], f)


def fetch_events():
    res = requests.get(
        FEED_URL,
        headers={"User-Agent": "Mozilla/5.0 (delta-bot)"},
        timeout=30,
    )
    res.raise_for_status()
    return res.json()


def topic_of(ev):
    """Return FOMC / CPI / NFP for a high-impact USD event we care about, else None."""
    if ev.get("country") != "USD" or ev.get("impact") != "High":
        return None
    title = ev.get("title", "")
    if "Speaks" in title:  # skip "FOMC Member X Speaks"
        return None
    for name, topic in TOPICS.items():
        if any(k in title for k in topic["keywords"]):
            return name
    return None


def upcoming_groups(events, now):
    """Group events by topic + day, keeping only releases inside the time window."""
    groups = {}
    for ev in events:
        topic = topic_of(ev)
        if not topic:
            continue
        try:
            when = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(UB_TZ)
        except (KeyError, ValueError):
            continue
        delta = when - now
        if not (-timedelta(hours=LOOKBACK_HOURS) <= delta <= timedelta(hours=LOOKAHEAD_HOURS)):
            continue
        key = f"{topic}:{when.date().isoformat()}"
        groups.setdefault(key, {"topic": topic, "events": []})["events"].append((when, ev))
    return groups


def facts_text(topic, events):
    lines = [f"Topic: {topic}", f"Background: {TOPICS[topic]['about']}", "Events:"]
    for when, ev in sorted(events, key=lambda x: x[0]):
        lines.append(
            f"- {ev.get('title')} | {when:%Y-%m-%d %H:%M} Улаанбаатарын цаг"
            f" | Forecast: {ev.get('forecast') or 'тодорхойгүй'}"
            f" | Previous: {ev.get('previous') or 'тодорхойгүй'}"
        )
    return "\n".join(lines)


def write_mongolian_post(facts: str) -> str:
    interaction = client.interactions.create(
        model=MODEL,
        input=f"{SYSTEM_PROMPT}\n\n{facts}",
        generation_config=GENERATION_CONFIG,
        timeout=90,  # never hang: give up after 90s, run() skips this event
    )
    # Newer SDK schema exposes output_text; older one uses outputs[-1].text
    text = getattr(interaction, "output_text", None) or interaction.outputs[-1].text
    return text.strip()


def build_message(body: str) -> str:
    footer = f"\n\n Санхүүгийн зөвлөгөө биш\n🔗 {CALENDAR_LINK}"
    return body[: DISCORD_LIMIT - len(footer)] + footer


def run():
    seen = load_seen()

    try:
        events = fetch_events()
    except Exception as e:
        print(f"Could not fetch calendar: {e}")
        return

    now = datetime.now(UB_TZ)
    groups = upcoming_groups(events, now)
    if not groups:
        print("No FOMC / CPI / NFP events in the next 24h.")
        return

    for key, group in groups.items():
        if key in seen:
            continue

        try:
            body = write_mongolian_post(facts_text(group["topic"], group["events"]))
            res = requests.post(
                WEBHOOK_URL,
                json={"content": build_message(body)},
                timeout=30,
            )
        except Exception as e:
            print(f"Skipped {key}: {e}")
            continue

        if res.status_code in (200, 204):
            seen.append(key)
            save_seen(seen)  # save right after each post so a crash can't cause duplicates
            print(f"Posted: {key}")
        else:
            print(f"Discord error {res.status_code}: {res.text}")


if __name__ == "__main__":
    run()