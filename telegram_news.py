#!/usr/bin/env python3
"""يرسل الأخبار العاجلة والحصرية (السعودية) إلى تليجرام. مكتبات بايثون الأساسية فقط."""
import json, os, re, sys, time, html, hashlib, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

# الكلمات اللي تخلي الخبر "مهم"
KEYWORDS = ["عاجل", "حصري", "حصريا", "حصرياً", "خاص", "حصرية"]
# البحث في أخبار Google باللغة العربية، السعودية
QUERIES = ["عاجل السعودية", "حصري السعودية", "عاجل", "مؤتمر السعودية", "مؤتمر صحفي السعودية", "منتدى السعودية"]
MAX_AGE_HOURS = 3        # لا ترسل خبر أقدم من كذا
MAX_PER_RUN = 8          # حد أقصى لكل تشغيل عشان ما تنزعج
STATE_FILE = "data/sent_news.json"

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
# أكثر من شخص؟ افصل بينهم بفاصلة: 111,222,@my_channel
CHAT_IDS = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]

def feed_url(q):
    return ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q + " when:1d")
            + "&hl=ar&gl=SA&ceid=SA:ar")

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 faris017-bot"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

def parse(xml_bytes):
    out = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src = (it.findtext("source") or "").strip()
        pub = it.findtext("pubDate")
        try:
            ts = parsedate_to_datetime(pub).timestamp() if pub else time.time()
        except Exception:
            ts = time.time()
        if title:
            out.append({"title": title, "link": link, "source": src, "ts": ts})
    return out

def norm(t):
    t = re.sub(r"\s+-\s+[^-]+$", "", t)          # شيل اسم المصدر من آخر العنوان
    return re.sub(r"[^\w]", "", t)[:60]

def is_important(t):
    return any(k in t for k in KEYWORDS) or any(w in t for w in ("مؤتمر", "منتدى", "قمة"))

def send(item):
    when = time.strftime("%H:%M", time.gmtime(item["ts"] + 3 * 3600))
    text = (f"🔴 <b>{html.escape(item['title'])}</b>\n"
            f"📰 {html.escape(item['source'] or 'مصدر')} · 🕒 {when}\n"
            f"<a href=\"{html.escape(item['link'])}\">اقرأ الخبر</a>")
    ok = 0
    for cid in CHAT_IDS:
        data = urllib.parse.urlencode({"chat_id": cid, "text": text, "parse_mode": "HTML",
                                       "disable_web_page_preview": "false"}).encode()
        try:
            urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data, timeout=20).read()
            ok += 1
        except Exception as e:
            print("فشل الإرسال إلى", cid, e)
    if not ok:
        raise RuntimeError("ما وصل لأحد")

def main():
    if not TOKEN or not CHAT_IDS:
        sys.exit("ناقص TELEGRAM_BOT_TOKEN أو TELEGRAM_CHAT_ID في أسرار GitHub")
    try:
        state = json.load(open(STATE_FILE, encoding="utf-8"))
    except Exception:
        state = {"seen": [], "first_run_done": False}
    seen = set(state["seen"])
    items, keys = [], set()
    for q in QUERIES:
        try:
            for it in parse(fetch(feed_url(q))):
                k = hashlib.md5(norm(it["title"]).encode()).hexdigest()[:12]
                if k in keys:
                    continue
                keys.add(k); it["key"] = k; items.append(it)
        except Exception as e:
            print("تعذر جلب:", q, e)
    cutoff = time.time() - MAX_AGE_HOURS * 3600
    fresh = sorted([i for i in items if i["key"] not in seen and i["ts"] >= cutoff
                    and is_important(i["title"])], key=lambda i: i["ts"])
    if not state.get("first_run_done"):
        fresh = fresh[-3:]   # أول مرة: أحدث ٣ بس، بدون إغراق
    sent = 0
    for it in fresh[-MAX_PER_RUN:]:
        try:
            send(it); sent += 1; time.sleep(1)
        except Exception as e:
            print("فشل الإرسال:", e)
    seen.update(i["key"] for i in items)
    state = {"seen": list(seen)[-3000:], "first_run_done": True}
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    json.dump(state, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"أُرسل {sent} خبر")

if __name__ == "__main__":
    main()
