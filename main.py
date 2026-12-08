import os, re, json, time, requests
from bs4 import BeautifulSoup

TOKEN = os.environ["BALE_TOKEN"]
OWNER = str(os.environ["BALE_CHAT_ID"])
DATA = os.environ.get("DATA_DIR", ".")
API = f"https://tapi.bale.ai/bot{TOKEN}"
STATE_FILE = os.path.join(DATA, "state.json")
MAX_MB = 45
UA = {"User-Agent": "Mozilla/5.0"}

def load():
    try:
        return json.load(open(STATE_FILE))
    except Exception:
        seed = [c.strip() for c in os.environ.get("CHANNELS", "").split(",") if c.strip()]
        return {"channels": seed, "last": {}, "offset": 0}

def save():
    json.dump(state, open(STATE_FILE, "w"))

state = load()

def send(text, chat=OWNER):
    for i in range(0, len(text), 3900):
        try:
            requests.post(f"{API}/sendMessage",
                          json={"chat_id": chat, "text": text[i:i+3900]}, timeout=30)
        except Exception as e:
            print("send error", e)
        time.sleep(1)

def send_file(method, field, url, caption):
    try:
        h = requests.get(url, headers=UA, stream=True, timeout=60)
        size = int(h.headers.get("Content-Length", 0))
        if size > MAX_MB * 1024 * 1024:
            return False
        data = h.content
        if len(data) > MAX_MB * 1024 * 1024:
            return False
        r = requests.post(f"{API}/{method}",
                          data={"chat_id": OWNER, "caption": caption[:1000]},
                          files={field: ("file", data)}, timeout=180)
        return r.json().get("ok", False)
    except Exception as e:
        print("media error", e)
        return False

def bg_url(el):
    m = re.search(r"url\('(.*?)'\)", el.get("style", ""))
    return m.group(1) if m else None

def fetch(ch):
    r = requests.get(f"https://t.me/s/{ch}", timeout=30, headers=UA)
    soup = BeautifulSoup(r.text, "html.parser")
    posts = []
    for m in soup.select(".tgme_widget_message"):
        pid = int(m["data-post"].split("/")[1])
        t = m.select_one(".tgme_widget_message_text")
        text = t.get_text("\n").strip() if t else ""
        photos = [u for u in (bg_url(p) for p in m.select(".tgme_widget_message_photo_wrap")) if u]
        v = m.select_one("video")
        video = v.get("src") if v else None
        th = m.select_one(".tgme_widget_message_video_thumb")
        thumb = bg_url(th) if th else None
        if text or photos or video or thumb:
            posts.append((pid, text, photos, video, thumb))
    return posts

def deliver(ch, pid, text, photos, video, thumb):
    link = f"https://t.me/{ch}/{pid}"
    full = f"📢 {ch}\n\n{text}\n\n{link}".strip()
    short = full if len(full) <= 1000 else f"📢 {ch}\n{link}"
    items = []
    if video:
        items.append(("sendVideo", "video", video))
    items += [("sendPhoto", "photo", u) for u in photos]
    if not items and thumb:  # ویدیوی بزرگ: فقط تصویر بندانگشتی
        items.append(("sendPhoto", "photo", thumb))
    if not items:
        send(full)
        return
    sent_any = False
    for i, (method, field, url) in enumerate(items):
        if send_file(method, field, url, short if i == 0 else ""):
            sent_any = True
        time.sleep(2)
    if not sent_any:
        send(full + "\n\n(مدیا منتقل نشد)")
    elif len(full) > 1000:
        send(text)

def add_channel(name):
    name = name.strip().lstrip("@")
    name = re.sub(r"^(https?://)?t\.me/(s/)?", "", name).split("/")[0]
    if not name:
        return "اسم کانال رو بنویس: /add name"
    if name in state["channels"]:
        return "این کانال از قبل هست."
    try:
        posts = fetch(name)
    except Exception:
        return "نتونستم کانال رو بخونم."
    if not posts:
        return "کانال پیدا نشد یا عمومی نیست (باید t.me/s/ داشته باشه)."
    state["channels"].append(name)
    state["last"][name] = max(p[0] for p in posts)
    save()
    return f"✅ {name} اضافه شد."

def handle_commands():
    try:
        r = requests.get(f"{API}/getUpdates",
                         params={"offset": state["offset"] + 1, "timeout": 0},
                         timeout=30).json()
    except Exception as e:
        print("updates error", e)
        return
    for u in r.get("result", []):
        state["offset"] = max(state["offset"], u["update_id"])
        msg = u.get("message") or {}
        if str(msg.get("chat", {}).get("id")) != OWNER:
            continue
        text = (msg.get("text") or "").strip()
        cmd, _, arg = text.partition(" ")
        if cmd == "/add":
            send(add_channel(arg))
        elif cmd == "/remove":
            n = arg.strip().lstrip("@")
            if n in state["channels"]:
                state["channels"].remove(n)
                state["last"].pop(n, None)
                send(f"🗑 {n} حذف شد.")
            else:
                send("این کانال توی لیست نیست.")
        elif cmd == "/list":
            send("کانال‌ها:\n" + "\n".join(state["channels"]) if state["channels"] else "لیست خالیه.")
        elif cmd in ("/help", "/start"):
            send("/add name\n/remove name\n/list")
    save()

def check_channels():
    for ch in list(state["channels"]):
        try:
            posts = fetch(ch)
            if ch not in state["last"]:
                state["last"][ch] = max([p[0] for p in posts], default=0)
                continue
            for p in sorted(posts):
                if p[0] > state["last"][ch]:
                    deliver(ch, *p)
                    state["last"][ch] = p[0]
        except Exception as e:
            print("error", ch, e)
        time.sleep(3)
    save()

last_check = 0
while True:
    handle_commands()
    if time.time() - last_check >= 60:
        check_channels()
        last_check = time.time()
    time.sleep(5)
