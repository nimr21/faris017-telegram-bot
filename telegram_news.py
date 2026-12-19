#!/usr/bin/env python3
"""يرسل الأخبار العاجلة والحصرية (السعودية) إلى تليجرام. مكتبات بايثون الأساسية فقط."""
import json, os, re, sys, time, html, hashlib, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

# الكلمات اللي تخلي الخبر "مهم"
KEYWORDS = ["عاجل", "حصري", "حصريا", "حصرياً", "خاص", "حصرية"]
# البحث في أخبار Google باللغة العربية، السعودية
QUERIES = ["عاجل السعودية", "حصري السعودية", "عاجل", "مؤتمر السعودية", "مؤتمر صحفي السعودية",
           "منتدى السعودية", "إطلاق السعودية", "اتفاقية السعودية", "رؤية 2030"]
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

# كلمات إضافية (تقدر تزيد عليها)
EXTRA = ["مؤتمر", "منتدى", "قمة", "إطلاق", "اطلاق", "تطلق", "يطلق", "اتفاقية", "اتفاقيه",
         "رؤية 2030", "رؤية المملكة", "رؤيه 2030"]

def is_important(t):
    t = t.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    return any(k in t for k in KEYWORDS) or any(w in t for w in EXTRA)


# ======================= تصميم البطاقة =======================
import shutil, subprocess, tempfile, uuid
HERE = os.path.dirname(os.path.abspath(__file__))
DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
          "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
# مكان النص في كل قالب (أعلى منطقة الكتابة، وأسفلها)
TEMPLATES = [("card_bg1.jpg", 400, 1690), ("card_bg2.jpg", 380, 1660)]

def clean_title(t):
    t = re.sub(r"\s+[-|–]\s+[^-|–]+$", "", t).strip()
    t = re.sub(r"^\s*(عاجل|حصري|حصرياً|حصريا|خاص)\s*[:|-]\s*", "", t)
    return t

def kicker_for(t, source):
    for k, lab in (("عاجل", "عاجل"), ("حصري", "حصري"), ("مؤتمر", "مؤتمر"), ("منتدى", "منتدى"),
                   ("قمة", "قمة"), ("اتفاقي", "اتفاقية"), ("رؤية", "رؤية 2030"),
                   ("إطلاق", "إطلاق"), ("اطلاق", "إطلاق"), ("تطلق", "إطلاق"), ("يطلق", "إطلاق")):
        if k in t:
            return f"{lab}  |  {source}" if source else lab
    return source or "خبر"

def card_html(item, bg, top, bottom):
    ts = time.gmtime(item["ts"] + 3 * 3600)
    date = f"{DAYS[ts.tm_wday]} {ts.tm_mday} {MONTHS[ts.tm_mon-1]} {ts.tm_year}"
    hh = time.strftime("%I:%M", ts).lstrip("0"); ampm = "صباحاً" if ts.tm_hour < 12 else "مساءً"
    title = clean_title(item["title"])
    head, sub = title, ""
    if ":" in title and len(title.split(":", 1)[0]) > 6:
        head, sub = [x.strip() for x in title.split(":", 1)]
    e = html.escape
    sub_html = f'<span class="hl">{e(sub)}</span>' if sub else ""
    head_html = e(head) + (":" if sub else "")
    return f"""<!doctype html><html dir="rtl"><head><meta charset="utf-8"><style>
@font-face{{font-family:P;font-weight:400;src:url(font_regular.woff2);unicode-range:U+0600-06FF,U+0750-077F,U+0870-08FF,U+FB50-FDFF,U+FE70-FEFF,U+200C-200F}}
@font-face{{font-family:P;font-weight:500;src:url(font_medium.woff2);unicode-range:U+0600-06FF,U+0750-077F,U+0870-08FF,U+FB50-FDFF,U+FE70-FEFF,U+200C-200F}}
@font-face{{font-family:P;font-weight:700;src:url(font_bold.woff2);unicode-range:U+0600-06FF,U+0750-077F,U+0870-08FF,U+FB50-FDFF,U+FE70-FEFF,U+200C-200F}}
@font-face{{font-family:P;font-weight:400 500;src:url(font_latin_regular.woff2);unicode-range:U+0000-00FF,U+2010-206F,U+20AC}}
@font-face{{font-family:P;font-weight:700;src:url(font_latin_bold.woff2);unicode-range:U+0000-00FF,U+2010-206F,U+20AC}}
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:1080px;height:1920px;overflow:hidden}}
body{{background:url({bg}) 0 0/1080px 1920px no-repeat;font-family:P,sans-serif;color:#0b4a2a}}
#box{{position:absolute;right:95px;left:95px;top:{top}px;height:{bottom-top}px;display:flex;flex-direction:column}}
.kick{{font-weight:700;font-size:44px;color:#127a3e}}
#mid{{flex:1;display:flex;flex-direction:column;justify-content:center}}
#h{{font-weight:700;font-size:118px;line-height:1.32;color:#0b4a2a}}
.hl{{display:block;color:#127a3e}}
.bar{{width:150px;height:6px;background:#b8924a;border-radius:3px;margin-top:46px}}
.time{{margin-top:30px;font-weight:500;font-size:38px;color:#127a3e}}
.foot{{font-size:31px;color:#666}}
</style></head><body><div id="box">
<div class="kick">{e(kicker_for(item["title"], item["source"]))}</div>
<div id="mid"><div id="h">{head_html}{sub_html}</div><div class="bar"></div>
<div class="time">{hh} {ampm} · بتوقيت الرياض</div></div>
<div class="foot">{date}  |  المصدر: {e(item["source"] or "-")}</div></div>
<script>
document.fonts.ready.then(()=>{{const h=document.getElementById('h'),m=document.getElementById('mid');
let s=124;h.style.fontSize=s+'px';while(s>56&&(h.offsetHeight+190>m.clientHeight)){{s-=4;h.style.fontSize=s+'px';}}
document.title='ok';}});
</script></body></html>"""

def find_chrome():
    for c in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if shutil.which(c):
            return shutil.which(c)
    return None

def render_card(item):
    chrome = find_chrome()
    if not chrome:
        return None
    day = int(time.strftime("%j", time.gmtime(item["ts"] + 3 * 3600)))
    bg, top, bottom = TEMPLATES[day % len(TEMPLATES)]   # يتغير الشكل يومياً
    page = os.path.join(HERE, f"_card_{uuid.uuid4().hex[:8]}.html")
    out = page.replace(".html", ".png")
    open(page, "w", encoding="utf-8").write(card_html(item, bg, top, bottom))
    try:
        subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", "--window-size=1080,1920",
                        "--virtual-time-budget=5000", f"--screenshot={out}", "file://" + page],
                       check=True, timeout=60, capture_output=True)
        return out if os.path.exists(out) else None
    except Exception as e:
        print("تعذر تصميم البطاقة:", e)
        return None
    finally:
        try: os.remove(page)
        except Exception: pass

def send_photo(path, caption):
    boundary = uuid.uuid4().hex
    img = open(path, "rb").read()
    ok = 0
    for cid in CHAT_IDS:
        parts = []
        for k, v in (("chat_id", cid), ("caption", caption), ("parse_mode", "HTML")):
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="card.png"\r\n'
                     f'Content-Type: image/png\r\n\r\n'.encode() + img + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendPhoto", data=b"".join(parts),
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            urllib.request.urlopen(req, timeout=40).read(); ok += 1
        except Exception as e:
            print("فشل إرسال الصورة إلى", cid, e)
    return ok > 0
# =============================================================

def send_raw(text):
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

def send(item):
    caption = (f"🔴 <b>{html.escape(clean_title(item['title']))}</b>\n"
               f"<a href=\"{html.escape(item['link'])}\">اقرأ الخبر</a>")
    card = render_card(item)
    if card:
        try:
            if send_photo(card, caption):
                return
        finally:
            try: os.remove(card)
            except Exception: pass
    # احتياط: لو ما انصممت البطاقة يرسل نص
    when = time.strftime("%H:%M", time.gmtime(item["ts"] + 3 * 3600))
    text = (f"🔴 <b>{html.escape(item['title'])}</b>\n"
            f"📰 {html.escape(item['source'] or 'مصدر')} · 🕒 {when}\n"
            f"<a href=\"{html.escape(item['link'])}\">اقرأ الخبر</a>")
    send_raw(text)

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
