import os, time, requests
from bs4 import BeautifulSoup

TOKEN = os.environ["BALE_TOKEN"]
CHAT = os.environ["BALE_CHAT_ID"]
CHANNELS = [c.strip() for c in os.environ["CHANNELS"].split(",")]
API = f"https://tapi.bale.ai/bot{TOKEN}"
last = {}

def send(text):
    for i in range(0, len(text), 3900):
        try:
            requests.post(f"{API}/sendMessage",
                          json={"chat_id": CHAT, "text": text[i:i+3900]},
                          timeout=30)
        except Exception as e:
            print("send error", e)
        time.sleep(2)

def fetch(ch):
    r = requests.get(f"https://t.me/s/{ch}", timeout=30,
                     headers={"User-Agent": "Mozilla/5.0"})
    soup = BeautifulSoup(r.text, "html.parser")
    posts = []
    for m in soup.select(".tgme_widget_message"):
        pid = int(m["data-post"].split("/")[1])
        t = m.select_one(".tgme_widget_message_text")
        text = t.get_text("\n").strip() if t else ""
        if m.select_one(".tgme_widget_message_photo_wrap"):
            text = "[عکس]\n" + text
        elif m.select_one(".tgme_widget_message_video_wrap"):
            text = "[ویدیو]\n" + text
        if text.strip():
            posts.append((pid, text))
    return posts

while True:
    for ch in CHANNELS:
        try:
            posts = fetch(ch)
            if ch not in last:  # اولین اجرا: فقط آخرین شماره رو ثبت کن
                last[ch] = max([p[0] for p in posts], default=0)
                continue
            for pid, text in posts:
                if pid > last[ch]:
                    send(f"📢 {ch}\n\n{text}\n\nhttps://t.me/{ch}/{pid}")
                    last[ch] = pid
        except Exception as e:
            print("error", ch, e)
        time.sleep(3)
    time.sleep(60)
