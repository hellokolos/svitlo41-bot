import html, json, os, re, urllib.parse, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

GROUP = "4.1"
API = "https://api.loe.lviv.ua/api/menus?page=1&type=photo-grafic"
SITE = "https://poweron.loe.lviv.ua/"
STATE = "state.json"


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, (dict, list)):
        for v in node.values() if isinstance(node, dict) else node:
            yield from strings(v)


def parse(data):
    days = {}
    for s in strings(data):
        text = re.sub(r"</(p|div)>|<br\s*/?>", "\n", s, flags=re.I)
        text = html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
        date = re.search(r"відключень на (\d{2}\.\d{2}\.\d{4})", text, re.I)
        line = re.search(r"Група\s*" + re.escape(GROUP) + r"\.([^\n]*?)(?=Група|\n|$)", text, re.I)
        if not date or not line:
            continue
        slots = [list(x) for x in re.findall(r"з\s*(\d{1,2}:\d{2})\s*до\s*(\d{1,2}:\d{2})", line[1])]
        if not slots and not re.search("Електроенергія є", line[1], re.I):
            continue  # незрозумілий рядок не вважаємо за "світло є"
        a = re.search(r"станом на (\d{1,2}:\d{2}) (\d{2})\.(\d{2})\.(\d{4})", text, re.I)
        asof = f"{a[4]}{a[3]}{a[2]} {a[1]:0>5}" if a else ""
        d = date[1]
        if d not in days or asof > days[d]["asof"]:
            days[d] = {"slots": slots, "asof": asof, "time": a[1] if a else "?"}
    return days


def describe(slots):
    return "\n".join(f"🔌 {a}–{b}" for a, b in slots) if slots else "✅ Без відключень"


def message(date, day, old):
    title = "Графік змінився" if old else "Новий графік"
    text = f"{title} на {date[:5]}, група {GROUP}\n\n{describe(day['slots'])}"
    if old:
        text += "\n\nБуло:\n" + describe(old["slots"])
    return text + f"\n\nстаном на {day['time']}\n{SITE}"


def updates(days, state, today):
    """Повертає (дата, повідомлення або None) для сьогодні й завтра."""
    for i in (0, 1):
        date = (today + timedelta(days=i)).strftime("%d.%m.%Y")
        day, old = days.get(date), state.get(date)
        if not day or (old and day["asof"] < old["asof"]):
            continue
        changed = not old or old["slots"] != day["slots"]
        yield date, message(date, day, old) if changed else None


def send(text):
    url = f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage"
    body = urllib.parse.urlencode({"chat_id": os.environ["CHAT_ID"], "text": text}).encode()
    urllib.request.urlopen(url, body, timeout=30).read()


def main():
    manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
    req = urllib.request.Request(API, headers={
        "Accept": "application/ld+json, application/json",
        "User-Agent": "Mozilla/5.0", "Origin": SITE[:-1], "Referer": SITE})
    days = parse(json.load(urllib.request.urlopen(req, timeout=30)))
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    sent = False
    for date, text in updates(days, state, datetime.now(ZoneInfo("Europe/Kyiv"))):
        if text:
            send(text)
            sent = True
        state[date] = days[date]
        with open(STATE, "w") as f:
            json.dump(state, f)
    if manual and not sent:
        now = "\n\n".join(f"{d}:\n{describe(v['slots'])}" for d, v in sorted(days.items()))
        send("Бот працює.\n\n" + (now or "Графік для групи на сайті не знайдено."))
    print("знайдено дат:", list(days))


if __name__ == "__main__":
    main()
