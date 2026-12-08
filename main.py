import os, re, json, time, base64, socket, requests
from urllib.parse import urlparse, parse_qs
from bs4 import BeautifulSoup

TOKEN = os.environ["BALE_TOKEN"]
OWNER = str(os.environ["BALE_CHAT_ID"])
DATA = os.environ.get("DATA_DIR", ".")
API = f"https://tapi.bale.ai/bot{TOKEN}"
STATE_FILE = os.path.join(DATA, "state.json")
MAX_MB = 45
UA = {"User-Agent": "Mozilla/5.0"}
LINK_RE = re.compile(
    r"(?:vmess|vless|trojan|ss|hysteria2|hy2|tuic)://[^\s<>\"']+"
    r"|(?:tg://proxy|https://t\.me/proxy)\?[^\s<>\"']+")


# ---------- state ----------
def load():
    try:
        return json.load(open(STATE_FILE))
    except Exception:
        seed = [c.strip() for c in os.environ.get("CHANNELS", "").split(",") if c.strip()]
        return {"channels": seed, "last": {}, "offset": 0}

def save():
    json.dump(state, open(STATE_FILE, "w"))

state = load()


# ---------- bale ----------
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


# ---------- telegram ----------
def bg_url(el):
    m = re.search(r"url\('(.*?)'\)", el.get("style", ""))
    return m.group(1) if m else None

def fetch(ch, q=None):
    r = requests.get(f"https://t.me/s/{ch}", params={"q": q} if q else None,
                     timeout=30, headers=UA)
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
    hit = any(w in text.lower() for w in state.get("watch", []))
    head = ("🔔 " if hit else "") + f"📢 {ch}"
    full = f"{head}\n\n{text}\n\n{link}".strip()
    short = full if len(full) <= 1000 else f"{head}\n{link}"
    items = []
    if video:
        items.append(("sendVideo", "video", video))
    items += [("sendPhoto", "photo", u) for u in photos]
    if not state.get("media", True):
        items, thumb = [], None
    if not items and thumb:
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


# ---------- channels ----------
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


# ---------- search ----------
def parse_search(arg):
    parts = arg.split()
    n, chs = 5, None
    while parts and (parts[-1].isdigit() or parts[-1].startswith("@")):
        t = parts.pop()
        if t.isdigit():
            n = int(t)
        else:
            chs = (chs or []) + [t[1:]]
    return " ".join(parts), n, chs

def search(q, n, chs=None):
    chs = chs or state["channels"]
    per = max(1, -(-n // max(1, len(chs))))
    out = []
    for ch in chs:
        try:
            for pid, text, *_ in list(reversed(fetch(ch, q)))[:per]:
                out.append(f"📢 {ch}\n{text[:600]}\nhttps://t.me/{ch}/{pid}")
        except Exception as e:
            print("search error", ch, e)
        time.sleep(1)
    return out[:n]


# ---------- vpn ----------
def host_port(link):
    try:
        if link.startswith("vmess://"):
            b = link[8:]
            b += "=" * (-len(b) % 4)
            j = json.loads(base64.b64decode(b))
            return j["add"], int(j["port"])
        u = urlparse(link)
        if "server=" in link:
            q = parse_qs(u.query)
            return q["server"][0], int(q["port"][0])
        return u.hostname, u.port
    except Exception:
        return None, None

def alive(link):
    h, p = host_port(link)
    if not h or not p:
        return None
    try:
        socket.create_connection((h, p), timeout=3).close()
        return True
    except Exception:
        return False

def find_links(n):
    seen, found = set(), []
    for ch in state.get("vpn_sources", []):
        try:
            for p in reversed(fetch(ch)):
                for l in LINK_RE.findall(p[1]):
                    l = l.rstrip(".,)")
                    if l not in seen:
                        seen.add(l)
                        found.append(l)
        except Exception as e:
            print("vpn source error", ch, e)
    good, unknown = [], []
    for l in found[:n * 2]:
        a = alive(l)
        if a:
            good.append("✅ " + l)
        elif a is None:
            unknown.append("❓ " + l)
    return (good + unknown)[:n]


# ---------- commands ----------
HELP = ("/add name\n/remove name\n/list\n"
        "/search کلمه 5 [@کانال]\n/last name 3\n"
        "/vpn 10\n/vpnsrc add|remove|list name\n"
        "/watch add|remove|list کلمه\n"
        "/media on|off\n/on /off /status /menu")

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
        elif cmd == "/search":
            q, n, chs = parse_search(arg)
            if not q:
                send("مثال: /search کلمه 5")
            else:
                res = search(q, n, chs)
                send("\n\n".join(res) if res else "چیزی پیدا نشد.")
        elif cmd == "/last":
            p = arg.split()
            if p:
                name = p[0].lstrip("@")
                n = int(p[1]) if len(p) > 1 and p[1].isdigit() else 3
                try:
                    for post in fetch(name)[-n:]:
                        deliver(name, *post)
                except Exception:
                    send("نتونستم کانال رو بخونم.")
        elif cmd == "/vpn":
            res = find_links(int(arg) if arg.strip().isdigit() else 10)
            send("\n\n".join(res) if res else "لینکی پیدا نشد. /vpnsrc add name")
        elif cmd == "/vpnsrc":
            sub, _, name = arg.partition(" ")
            name = name.strip().lstrip("@")
            src = state.setdefault("vpn_sources", [])
            if sub == "add" and name and name not in src:
                src.append(name)
                send(f"✅ {name} به منابع اضافه شد.")
            elif sub == "remove" and name in src:
                src.remove(name)
                send(f"🗑 {name} حذف شد.")
            else:
                send("منابع:\n" + ("\n".join(src) if src else "خالی"))
        elif cmd == "/watch":
            sub, _, word = arg.partition(" ")
            word = word.strip().lower()
            w = state.setdefault("watch", [])
            if sub == "add" and word and word not in w:
                w.append(word)
                send(f"🔔 «{word}» اضافه شد.")
            elif sub == "remove" and word in w:
                w.remove(word)
                send(f"🗑 «{word}» حذف شد.")
            else:
                send("کلمه‌ها:\n" + ("\n".join(w) if w else "خالی"))
        elif cmd == "/media":
            state["media"] = arg.strip() != "off"
            send("مدیا " + ("روشن" if state["media"] else "خاموش"))
        elif cmd == "/off":
            state["on"] = False
            send("⏸ خاموش شد. چک کانال‌ها و دانلود مدیا متوقف شد.\nبرای روشن کردن: /on")
        elif cmd == "/on":
            state["on"] = True
            state["last"] = {}  # پست‌های زمان خاموشی رد می‌شن
            send("▶️ روشن شد. از پست‌های جدید ادامه می‌دم.")
        elif cmd == "/status":
            send(f"وضعیت: {'روشن' if state.get('on', True) else 'خاموش'}\n"
                 f"مدیا: {'روشن' if state.get('media', True) else 'خاموش'}\n"
                 f"کانال‌ها: {len(state['channels'])}\n"
                 f"کلمه‌های هشدار: {', '.join(state.get('watch', [])) or 'ندارم'}")
        elif cmd == "/menu":
            try:
                requests.post(f"{API}/sendMessage", json={
                    "chat_id": OWNER, "text": "منو",
                    "reply_markup": {"keyboard": [
                        [{"text": "/on"}, {"text": "/off"}],
                        [{"text": "/status"}, {"text": "/list"}]],
                        "resize_keyboard": True}}, timeout=30)
            except Exception as e:
                print("menu error", e)
        elif cmd in ("/help", "/start"):
            send(HELP)
    save()


# ---------- main loop ----------
last_check = 0
while True:
    handle_commands()
    if state.get("on", True):
        if time.time() - last_check >= 60:
            check_channels()
            last_check = time.time()
        time.sleep(5)
    else:
        time.sleep(15)
