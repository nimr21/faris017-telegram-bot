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

TOKEN = re.sub(r"\s+", "", os.environ.get("TELEGRAM_BOT_TOKEN", ""))  # يشيل أي مسافة أو سطر جديد انلصق بالغلط
# أكثر من شخص؟ افصل بينهم بفاصلة: 111,222,@my_channel
CHAT_IDS = [re.sub(r"\s+", "", c) for c in re.split(r"[,،]", os.environ.get("TELEGRAM_CHAT_ID", "")) if c.strip()]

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

def bing_url(q):
    return ("https://www.bing.com/news/search?format=rss&setlang=ar&cc=SA&q="
            + urllib.parse.quote(q))

def parse_bing(xml_bytes):
    """أخبار Bing: فيها صورة لكل خبر ورابط الناشر الأصلي"""
    out = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        try:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
            if q.get("url"):
                link = q["url"][0]
        except Exception:
            pass
        src = img = ""
        for ch in it:
            tag = ch.tag.split("}")[-1]
            if tag == "Source":
                src = (ch.text or "").strip()
            elif tag == "Image":
                img = (ch.text or "").strip()
        if img:
            img = img.replace("http://", "https://") + "&w=1200&h=800&c=14"
        pub = it.findtext("pubDate")
        try:
            ts = parsedate_to_datetime(pub).timestamp() if pub else time.time()
        except Exception:
            ts = time.time()
        if title:
            out.append({"title": title.rstrip(".… "), "link": link, "source": src, "ts": ts, "image": img})
    return out

def similar(a, b):
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / min(len(wa), len(wb)) >= 0.6

def get_image(item):
    """يجيب صورة الخبر: أول شي الصورة الأصلية من موقع الخبر، وإذا ما لقى صورة Bing"""
    cands = []
    link = item.get("link", "")
    if link and "news.google.com" not in link and "bing.com" not in link:
        try:
            page = fetch(link)[:400000].decode("utf-8", "ignore")
            m = (re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', page)
                 or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', page))
            if m:
                cands.append(html.unescape(m.group(1)))
        except Exception as e:
            print("ما قدرت أفتح صفحة الخبر:", e)
    if item.get("image"):
        cands.append(item["image"])
    for u in cands:
        try:
            if u.startswith("//"):
                u = "https:" + u
            data = fetch(u)
            if len(data) < 8000 or not (data[:3] == b"\xff\xd8\xff" or data[:4] == b"\x89PNG" or data[8:12] == b"WEBP"):
                continue
            ext = ".png" if data[:4] == b"\x89PNG" else (".webp" if data[8:12] == b"WEBP" else ".jpg")
            path = os.path.join(HERE, f"_img_{uuid.uuid4().hex[:8]}{ext}")
            open(path, "wb").write(data)
            return path
        except Exception as e:
            print("تعذر تنزيل الصورة:", e)
    return None

def norm(t):
    t = re.sub(r"\s+-\s+[^-]+$", "", t)          # شيل اسم المصدر من آخر العنوان
    return re.sub(r"[^\w]", "", t)[:60]

# كلمات إضافية (تقدر تزيد عليها)
EXTRA = ["مؤتمر", "منتدى", "قمة", "إطلاق", "اطلاق", "تطلق", "يطلق", "اتفاقية", "اتفاقيه",
         "رؤية 2030", "رؤية المملكة", "رؤيه 2030"]

# لازم الخبر يخص السعودية (أو مصدره سعودي)
SAUDI_WORDS = ["السعودية", "السعودي", "المملكة", "سعودي", "ولي العهد", "خادم الحرمين", "الملك سلمان",
               "محمد بن سلمان", "الرياض", "جدة", "مكة", "المدينة المنورة", "الدمام", "نيوم", "رؤية 2030",
               "واس", "صندوق الاستثمارات", "أرامكو", "ارامكو", "مجلس الوزراء", "وزير الخارجية فيصل",
               "فيصل بن فرحان", "أمير منطقة", "امير منطقة", "الشورى", "الحرمين"]
SAUDI_SOURCES = ["واس", "سبق", "عكاظ", "الرياض", "الوطن", "المدينة", "اليوم", "مكة", "الاقتصادية",
                 "الشرق الأوسط", "العربية", "الإخبارية", "عاجل", "المواطن", "أخبار 24", "الحدث", "SPA", "Arab News",
                 "Saudi Gazette"]

def is_saudi(t, source=""):
    t = t.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    return any(w in t for w in SAUDI_WORDS) or any(src.lower() in (source or "").lower() for src in SAUDI_SOURCES)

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
    t = re.sub(r"^\s*(عاجل|حصري|حصرياً|حصريا|خاص)\s*[:|\-–.،|]+\s*", "", t)
    t = re.sub(r"^\s*(عاجل|حصري|حصرياً|حصريا|خاص)\s+", "", t)
    return t

def kicker_for(t, source):
    for k, lab in (("عاجل", "عاجل"), ("حصري", "حصري"), ("مؤتمر", "مؤتمر"), ("منتدى", "منتدى"),
                   ("قمة", "قمة"), ("اتفاقي", "اتفاقية"), ("رؤية", "رؤية 2030"),
                   ("إطلاق", "إطلاق"), ("اطلاق", "إطلاق"), ("تطلق", "إطلاق"), ("يطلق", "إطلاق")):
        if k in t:
            return f"{lab}  |  {source}" if source else lab
    return source or "خبر"

def card_html(item, bg, top, bottom, photo=None):
    ts = time.gmtime(item["ts"] + 3 * 3600)
    date = f"{DAYS[ts.tm_wday]} {ts.tm_mday} {MONTHS[ts.tm_mon-1]} {ts.tm_year}"
    hh = time.strftime("%I:%M", ts).lstrip("0"); ampm = "صباحاً" if ts.tm_hour < 12 else "مساءً"
    title = clean_title(item["title"])
    head, sub = title, ""
    if ":" in title and len(title.split(":", 1)[0]) > 6:
        head, sub = [x.strip() for x in title.split(":", 1)]
    e = html.escape
    photo_html = f'<div id="ph"><img src="{os.path.basename(photo)}"></div>' if photo else ""
    start, extra = (78, 190 + 660) if photo else (92, 190)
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
.kick{{font-weight:700;font-size:40px;color:#127a3e;text-align:center}}
#mid{{flex:1;display:flex;flex-direction:column;justify-content:center}}
#h{{font-weight:700;font-size:92px;line-height:1.4;color:#0b4a2a;text-align:center;padding:0 20px}}
.hl{{display:block;color:#127a3e}}
.bar{{width:150px;height:6px;background:#b8924a;border-radius:3px;margin:46px auto 0}}
.time{{margin-top:30px;font-weight:500;font-size:36px;color:#127a3e;text-align:center}}
.foot{{font-size:30px;color:#666;text-align:center}}
#ph{{margin-top:44px;height:600px;border-radius:30px;padding:10px;background:#fffaf0;
     box-shadow:0 0 0 2px #c9a85c, 0 18px 40px rgba(11,74,42,.16)}}
#ph img{{width:100%;height:100%;object-fit:cover;border-radius:22px;display:block}}
</style></head><body><div id="box">
<div class="kick">{e(item["source"] or "")}</div>
<div id="mid"><div id="h">{head_html}{sub_html}</div>{photo_html}<div class="bar"></div>
<div class="time">{hh} {ampm} · بتوقيت الرياض</div></div>
<div class="foot">{date}  |  المصدر: {e(item["source"] or "-")}</div></div>
<script>
document.fonts.ready.then(()=>{{const h=document.getElementById('h'),m=document.getElementById('mid');
let s={start};h.style.fontSize=s+'px';while(s>50&&(h.offsetHeight+{extra}>m.clientHeight)){{s-=4;h.style.fontSize=s+'px';}}
document.title='ok';}});
</script></body></html>"""

def find_chrome():
    for c in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if shutil.which(c):
            return shutil.which(c)
    return None

def render_card(item, photo=None):
    chrome = find_chrome()
    if not chrome:
        return None
    day = int(time.strftime("%j", time.gmtime(item["ts"] + 3 * 3600)))
    bg, top, bottom = TEMPLATES[day % len(TEMPLATES)]   # يتغير الشكل يومياً
    page = os.path.join(HERE, f"_card_{uuid.uuid4().hex[:8]}.html")
    out = page.replace(".html", ".png")
    open(page, "w", encoding="utf-8").write(card_html(item, bg, top, bottom, photo))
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

# ======================= المقاطع الرسمية =======================
# قنوات يوتيوب رسمية (رقم القناة متأكد منه)
YT_CHANNELS = {"قناة الإخبارية": "UCV01ajGl6nt09h40iDoHDNg"}
VIDEO_WAIT_HOURS = 12      # كم ساعة يظل البوت يدوّر على مقطع للخبر
STOP = set("في من على إلى الى عن مع بعد قبل خلال حول بين أن ان التي الذي هذا هذه تلك ذلك و أو او ثم قد لا ما لم لن كل عبر ضمن لدى عند".split())

def words(t):
    t = re.sub(r"[^\w\s]", " ", clean_title(t))
    out = set()
    for w in t.split():
        w = re.sub(r"^(وال|بال|كال|فال|لل|ال|و)", "", w)
        if len(w) >= 3 and w not in STOP:
            out.add(w)
    return out

def fetch_videos():
    vids = []
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    for name, cid in YT_CHANNELS.items():
        try:
            root = ET.fromstring(fetch("https://www.youtube.com/feeds/videos.xml?channel_id=" + cid))
            for e in root.findall("a:entry", ns):
                vid = e.findtext("yt:videoId", "", ns); title = e.findtext("a:title", "", ns)
                pub = e.findtext("a:published", "", ns)
                try:
                    ts = time.mktime(time.strptime(pub[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
                except Exception:
                    ts = time.time()
                vids.append({"id": vid, "title": title, "ts": ts, "channel": name})
        except Exception as ex:
            print("تعذر جلب مقاطع", name, ex)
    return vids

def match_video(item, vids, used):
    a = words(item["title"])
    best, score = None, 0
    for v in vids:
        if v["id"] in used or v["ts"] < item["ts"] - 6 * 3600:
            continue
        b = words(v["title"]); common = len(a & b)
        if common >= 3 and common / max(1, min(len(a), len(b))) >= 0.4 and common > score:
            best, score = v, common
    return best

# مناسبات نبي مقاطعها حتى لو ما انرسل عنها خبر
VIDEO_EVENTS = ["تكريم", "يكرم", "تكرم", "تكرّم", "يكرّم", "تدشين", "يدشن", "تدشن", "افتتاح", "يفتتح", "تفتتح",
                "حفل", "تخريج", "يرعى", "رعاية", "يستقبل", "استقبال", "توقيع", "كلمة", "قمة", "مؤتمر", "منتدى",
                "إطلاق", "يطلق", "تطلق", "اتفاقية", "رؤية 2030", "عاجل"]
MAX_VIDEOS_PER_RUN = 3

def video_is_wanted(v):
    t = v["title"].translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    return any(w in t for w in VIDEO_EVENTS)

def send_video(item, v):
    text = (f"🎥 <b>مقطع رسمي عن الخبر</b>\n{html.escape(v['title'])}\n"
            f"📺 {html.escape(v['channel'])}\nhttps://www.youtube.com/watch?v={v['id']}")
    send_raw(text)
# =============================================================

def send(item):
    caption = (f"🔴 <b>{html.escape(clean_title(item['title']))}</b>\n"
               f"<a href=\"{html.escape(item['link'])}\">اقرأ الخبر</a>")
    photo = get_image(item)
    card = render_card(item, photo)
    if photo:
        try: os.remove(photo)
        except Exception: pass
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
    def add(it):
        k = hashlib.md5(norm(it["title"]).encode()).hexdigest()[:12]
        if k in keys:
            return
        for o in items:                       # نفس الخبر من مصدر ثاني؟ ندمجهم
            if similar(o["title"], it["title"]):
                if it.get("image") and not o.get("image"):
                    o["image"] = it["image"]
                    if "news.google.com" in o["link"]:
                        o["link"] = it["link"]
                keys.add(k); return
        keys.add(k); it["key"] = k; items.append(it)
    for q in QUERIES:
        for url, parser in ((bing_url(q), parse_bing), (feed_url(q), parse)):
            try:
                for it in parser(fetch(url)):
                    add(it)
            except Exception as e:
                print("تعذر جلب:", q, e)
    recent = state.get("recent", [])
    cutoff = time.time() - MAX_AGE_HOURS * 3600
    fresh = sorted([i for i in items if i["key"] not in seen and i["ts"] >= cutoff
                    and is_important(i["title"]) and is_saudi(i["title"], i["source"])
                    and not any(similar(i["title"], r) for r in recent)], key=lambda i: i["ts"])
    if not state.get("first_run_done"):
        fresh = fresh[-3:]   # أول مرة: أحدث ٣ بس، بدون إغراق
    pending = state.get("pending", [])
    used = set(state.get("used_videos", []))
    sent = 0
    for it in fresh[-MAX_PER_RUN:]:
        try:
            send(it); sent += 1; time.sleep(1)
            pending.append({"title": it["title"], "ts": it["ts"], "sent_at": time.time()})
            recent.append(it["title"])
        except Exception as e:
            print("فشل الإرسال:", e)
    # دوّر على مقطع رسمي للأخبار اللي انرسلت (المقطع أحياناً ينزل بعد الخبر بساعات)
    pending = [x for x in pending if time.time() - x["sent_at"] < VIDEO_WAIT_HOURS * 3600]
    vids = fetch_videos()
    if pending:
        still = []
        for x in pending:
            v = match_video(x, vids, used)
            if v:
                try:
                    send_video(x, v); used.add(v["id"]); print("أُرسل مقطع:", v["title"])
                    continue
                except Exception as e:
                    print("فشل إرسال المقطع:", e)
            still.append(x)
        pending = still
    # مقاطع رسمية لمناسبات مهمة (تكريم، تدشين، افتتاح...) حتى لو ما فيه خبر
    first_videos = not state.get("videos_started")
    nv = 0
    for v in sorted(vids, key=lambda v: v["ts"]):
        if v["id"] in used:
            continue
        if first_videos or time.time() - v["ts"] > MAX_AGE_HOURS * 3600:
            used.add(v["id"]); continue          # أول مرة: لا نرسل القديم
        if video_is_wanted(v) and nv < MAX_VIDEOS_PER_RUN:
            try:
                send_raw(f"🎥 <b>{html.escape(v['title'])}</b>\n📺 {html.escape(v['channel'])}\n"
                         f"https://www.youtube.com/watch?v={v['id']}")
                nv += 1; print("أُرسل مقطع مناسبة:", v["title"])
            except Exception as e:
                print("فشل إرسال المقطع:", e)
        used.add(v["id"])
    seen.update(i["key"] for i in items)
    state = {"seen": list(seen)[-3000:], "first_run_done": True,
             "pending": pending[-50:], "used_videos": list(used)[-500:], "recent": recent[-300:], "videos_started": True}
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    json.dump(state, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"أُرسل {sent} خبر")

if __name__ == "__main__":
    main()
