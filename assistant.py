USE_ELEVENLABS = False
import re
import arya_cloud
import sys
import asyncio
import datetime
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import os
from google import genai

# Render ke environment variable se key uthana (dono formats support karega)
api_key = (
    os.environ.get("GEMINI-API-KEY")
    or os.environ.get("GEMINI_API_KEY")
    or os.environ.get("GEMINIAPI-KEY")
)

if not api_key:
    raise ValueError("API key nahi mili! Render Environment Variables check karein.")
client = genai.Client(api_key=api_key)
VOICE = "hi-IN-SwaraNeural"
WAKE_WORDS = ["arya", "आर्या", "aarya", "आ रहा", "aria", "yaariyan", "यारियां", "ariyan"]
NOTES_FILE = os.path.expanduser("~/arya_notes.txt")
MEMORY_FILE = os.path.expanduser("~/arya_memory.json")
EXPENSE_FILE = os.path.expanduser("~/arya_expenses.txt")
BUDGET_FILE = os.path.expanduser("~/arya_budget.txt")
FACTS_FILE = os.path.expanduser("~/arya_facts.json")
DIARY_FILE = os.path.expanduser("~/arya_diary.txt")
TELEGRAM_BOT_TOKEN = os.environ.get("ARYA_TG_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("ARYA_TG_CHAT_ID", "")

music_process = None
current_mode = "normal"  # normal, funny, serious, gutter, girlfriend
low_battery_alerted = False
REMINDERS = []  # [(HH:MM, msg)]

def load_memory():
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []

def save_memory(history):
    try:
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history[-20:], f, ensure_ascii=False, indent=2)
    except Exception:
        pass

chat_history = load_memory()
def speak(text):
    print(f"Arya ({current_mode}): {text}")
    if os.environ.get("RENDER"):
        return
    try:
        subprocess.run(["termux-tts-speak", text])
    except Exception as e:
        print(f"TTS error: {e}")

def listen(active=False):
    try:

        prompt = f"Sun rahi hoon [{current_mode}]... (Boliye)" if active else "Sleep mode... ('Arya' bolkar jagayein)"
        print(prompt)
        result = subprocess.run(
            ["termux-speech-to-text"],
            capture_output=True,
            text=True,
            timeout=15
        )
        return result.stdout.strip()
    except Exception as e:
        print(f"Mic error: {e}")
        return ""

def battery_monitor():
    """Background mein low battery check karta hai"""
    global low_battery_alerted
    while True:
        try:
            res = subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=5)
            info = json.loads(res.stdout)
            pct = int(info.get("percentage", 100))
            status = info.get("status", "")
            if pct <= 15 and status != "CHARGING" and not low_battery_alerted:
                low_battery_alerted = True
                speak(f"Rajababu, phone ki battery sirf {pct} percent bachi hai. Please charger laga lo.")
            elif pct > 20:
                low_battery_alerted = False
        except Exception:
            pass
        time.sleep(120)

def clean_query(query, extra_remove=None):
    clean_q = query.lower()
    remove_words = [
        "open youtube", "youtube par", "youtube mein", "youtube me", "youtube",
        "यूट्यूब", "u tube", "utube", "background mein", "background me", "background",
        "audio", "mpv", "play karo", "play", "kholo", "open", "karo", "chalao",
        "bajao", "lagao", "music", "gaana", "gana", "song", "mein", "me", "par",
        "ka", "ki", "ke", "google", "search", "dhundho", "maps", "map", "rasta",
        "note", "likho", "save", "remember", "yaad rakhna", "call", "ko", "phone"
    ] + WAKE_WORDS + (extra_remove or [])
    for w in remove_words:
        clean_q = re.sub(r"\b" + re.escape(w) + r"\b", " ", clean_q)
    return " ".join(clean_q.split()).strip()

def stop_background_music(silent=False):
    global music_process
    if music_process and music_process.poll() is None:
        music_process.terminate()
        music_process = None
        speak("Background gaana rok diya, Rajababu.")
    else:
        subprocess.run(["pkill", "-f", "mpv --no-video"])
        if not silent: speak("Koi background gaana nahi chal raha tha.")

def play_background_music(query):
    global music_process
    stop_background_music()
    clean_q = clean_query(query)
    if not clean_q:
        speak("Kaun sa gaana background mein chalana hai, Rajababu?")
        return
    speak(f"{clean_q} background mein play kar rahi hoon. Rokne ke liye 'gaana roko' bolna.")
    try:
        res = subprocess.run(
            ["yt-dlp", f"ytsearch1:{clean_q}", "-f", "bestaudio", "-g", "--no-warnings"],
            capture_output=True, text=True, timeout=20
        )
        lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
        if not lines:
            raise ValueError("Audio stream URL nahi mila")
        music_process = subprocess.Popen(["mpv", "--no-video", "--no-terminal", lines[0]])
    except Exception as e:
        print(f"Background Music Error: {e}")
        speak("Background mein gaana chalane mein dikkat aayi.")

def open_youtube(query):
    clean_q = clean_query(query)
    if not clean_q:
        speak("YouTube khol rahi hoon.")
        subprocess.run(["termux-open-url", "vnd.youtube://"])
        input("\n[YouTube khul gaya... Dobara sunne ke liye Enter dabayein] ")
        return
    speak(f"{clean_q} play kar rahi hoon.")
    try:
        res = subprocess.run(
            ["yt-dlp", f"ytsearch1:{clean_q}", "--get-id", "--no-warnings"],
            capture_output=True, text=True, timeout=15
        )
        lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
        if not lines:
            raise ValueError("Video ID nahi mili")
        subprocess.run(["termux-open-url", f"vnd.youtube://{lines[0]}"])
        input("\n[Gaana chal raha hai... Dobara sunne ke liye Enter dabayein] ")
    except Exception as e:
        print(f"YouTube error: {e}")
        encoded = urllib.parse.quote(clean_q)
        subprocess.run(["termux-open-url", f"https://www.youtube.com/results?search_query={encoded}"])
        input("\n[App khul gaya... Dobara sunne ke liye Enter dabayein] ")

def handle_wifi_info():
    try:
        res = subprocess.run(["termux-wifi-connectioninfo"], capture_output=True, text=True, timeout=5)
        info = json.loads(res.stdout)
        ssid = info.get("ssid", "Unknown")
        ip = info.get("ip", "Unknown")
        speed = info.get("link_speed_mbps", "?")
        speak(f"Aap {ssid} Wi-Fi se jude hain. Aapka IP address {ip} hai aur link speed {speed} Mbps hai.")
    except Exception as e:
        print(f"Wi-Fi error: {e}")
        speak("Wi-Fi info nahi mil payi. Check karein ki Wi-Fi ON hai aur Termux:API permission hai.")

def handle_good_morning():
    now = datetime.datetime.now()
    date_str = now.strftime("%d %B %Y, %A")
    time_str = now.strftime("%I:%M %p")
    brief = f"Good morning Rajababu! Aaj {date_str} hai aur abhi {time_str} ho rahe hain. "

    try:
        res = subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=5)
        pct = json.loads(res.stdout).get("percentage", "?")
        brief += f"Aapki battery {pct} percent hai. "
    except Exception:
        pass

    try:
        req = urllib.request.Request("https://wttr.in/?format=%C+%t", headers={"User-Agent": "curl/7.68.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            brief += f"Bahar ka mausam hai {resp.read().decode('utf-8').strip()}. "
    except Exception:
        pass

    try:
        with urllib.request.urlopen("https://news.google.com/rss?hl=hi&gl=IN&ceid=IN:hi", timeout=8) as resp:
            root = ET.fromstring(resp.read())
        items = root.findall(".//item")[:3]
        headlines = [item.find("title").text.split(" - ")[0] for item in items if item.find("title") is not None]
        if headlines:
            brief += "Top 3 khabrein hain: " + ". ".join(headlines)
    except Exception:
        pass

    speak(brief)

def handle_call(query):
    digits = "".join(re.findall(r"\d+", query))
    if len(digits) >= 10:
        speak(f"{digits} par call laga rahi hoon.")
        subprocess.run(["termux-telephony-call", digits])
        return
    name = clean_query(query, ["lagao", "laga", "dial", "कॉल", "फोन"])
    if not name:
        speak("Kisko call lagana hai, Rajababu?")
        return
    try:
        res = subprocess.run(["termux-contact-list"], capture_output=True, text=True, timeout=10)
        contacts = json.loads(res.stdout)
        for c in contacts:
            if name in c.get("name", "").lower():
                number = c.get("number", "").replace(" ", "")
                speak(f"{c.get('name')} ko call laga rahi hoon.")
                subprocess.run(["termux-telephony-call", number])
                return
        speak(f"Contacts mein {name} naam nahi mila.")
    except Exception as e:
        print(f"Call error: {e}")
        speak("Contacts access karne mein dikkat aayi.")


def handle_send_sms(query):
    # Example: "9876543210 ko sms bhejo main aa raha hoon"
    digits = "".join(re.findall(r"\d+", query))
    if len(digits) >= 10:
        num = digits[:10]
        msg = re.sub(r".*(bhejo|send|likho|बोलो|भेजो)", "", query, flags=re.IGNORECASE).strip()
        if not msg:
            speak("Message mein kya likhna hai, Rajababu?")
            return
        try:
            subprocess.run(["termux-sms-send", "-n", num, msg], timeout=10)
            speak(f"{num} par SMS bhej diya: {msg}")
        except Exception as e:
            print(f"SMS send error: {e}")
            speak("SMS bhejne mein dikkat aayi. Termux:API SMS permission check karein.")
    else:
        speak("SMS bhejne ke liye 10 digit ka number bhi boliye.")

def handle_sms():
    try:
        res = subprocess.run(["termux-sms-list", "-l", "3"], capture_output=True, text=True, timeout=10)
        msgs = json.loads(res.stdout)
        if not msgs:
            speak("Koi naya message nahi mila.")
            return
        latest = msgs[0]
        speak(f"Aakhiri message {latest.get('number', 'Unknown')} se aaya hai: {latest.get('body', '')[:150]}")
    except Exception as e:
        print(f"SMS error: {e}")
        speak("SMS padhne mein dikkat aayi.")

def handle_location():
    try:
        speak("Location check kar rahi hoon.")
        res = subprocess.run(["termux-location"], capture_output=True, text=True, timeout=15)
        loc = json.loads(res.stdout)
        lat, lon = loc.get("latitude"), loc.get("longitude")
        if lat and lon:
            speak(f"Aapki location hai latitude {lat:.3f}, longitude {lon:.3f}.")
            subprocess.run(["termux-open-url", f"https://www.google.com/maps?q={lat},{lon}"])
            input("\n[Maps khul gaya... Dobara sunne ke liye Enter dabayein] ")
        else:
            speak("Location nahi mil payi.")
    except Exception as e:
        print(f"Location error: {e}")
        speak("Location access karne mein error aaya.")

def handle_camera(low):
    cam_id = "1" if any(w in low for w in ["selfie", "front", "aage"]) else "0"
    filename = os.path.expanduser(f"~/arya_photo_{int(time.time())}.jpg")
    speak("Photo khinch rahi hoon, smile!")
    try:
        subprocess.run(["termux-camera-photo", "-c", cam_id, filename], timeout=10)
        speak("Photo save ho gayi.")
        print(f"Saved: {filename}")
    except Exception as e:
        print(f"Camera error: {e}")
        speak("Photo lene mein dikkat aayi.")

def handle_timer(query):
    nums = re.findall(r"\d+", query)
    if not nums:
        speak("Kitne minute ya second ka timer lagana hai?")
        return
    val = int(nums[0])
    is_sec = any(w in query.lower() for w in ["sec", "second", "सेकंड"])
    seconds = val if is_sec else val * 60
    unit = "second" if is_sec else "minute"
    speak(f"{val} {unit} ka timer laga diya, Rajababu.")

    def _alert():
        time.sleep(seconds)
        speak(f"Rajababu! Aapka {val} {unit} ka timer poora ho gaya hai.")

    threading.Thread(target=_alert, daemon=True).start()

def tell_time_date(low):
    now = datetime.datetime.now()
    if any(w in low for w in ["date", "tarikh", "tarkih", "din", "today", "aaj kya"]):
        speak(f"Aaj {now.strftime('%d %B %Y, %A')} hai, Rajababu.")
    else:
        speak(f"Abhi {now.strftime('%I:%M %p')} ho rahe hain, Rajababu.")

def get_weather():
    speak("Mausam check kar rahi hoon.")
    try:
        req = urllib.request.Request("https://wttr.in/?format=%C+%t", headers={"User-Agent": "curl/7.68.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            speak(f"Abhi bahar ka mausam hai: {resp.read().decode('utf-8').strip()}")
    except Exception as e:
        print(f"Weather error: {e}")
        speak("Abhi mausam ki jankari nahi mil pa rahi hai.")

def get_news():
    speak("Aaj ki taaza khabrein sun rahi hoon.")
    try:
        with urllib.request.urlopen("https://news.google.com/rss?hl=hi&gl=IN&ceid=IN:hi", timeout=10) as resp:
            root = ET.fromstring(resp.read())
        items = root.findall(".//item")[:3]
        headlines = [item.find("title").text.split(" - ")[0] for item in items if item.find("title") is not None]
        speak("Top 3 khabrein hain: " + ". ".join(headlines) if headlines else "Abhi koi khabar nahi mili.")
    except Exception as e:
        print(f"News error: {e}")
        speak("News laane mein thodi dikkat aayi.")

def handle_battery():
    try:
        res = subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=5)
        info = json.loads(res.stdout)
        pct = info.get("percentage", "?")
        status = info.get("status", "")
        msg = f"Aapke phone ki battery {pct} percent hai"
        msg += " aur charging par hai." if status == "CHARGING" else "."
        speak(msg)
    except Exception as e:
        print(f"Battery error: {e}")
        speak("Battery status nahi padh pa rahi.")

def handle_torch(low):
    if any(w in low for w in ["off", "band", "bujha"]):
        subprocess.run(["termux-torch", "off"])
        speak("Torch band kar di.")
    else:
        subprocess.run(["termux-torch", "on"])
        speak("Torch chalu kar di.")

def handle_volume(low):
    try:
        if any(w in low for w in ["full", "zyada", "badha", "100", "max"]):
            subprocess.run(["termux-volume", "music", "15"])
            speak("Volume full kar diya.")
        elif any(w in low for w in ["kam", "low", "mute", "zero"]):
            subprocess.run(["termux-volume", "music", "3"])
            speak("Volume kam kar diya.")
        else:
            subprocess.run(["termux-volume", "music", "8"])
            speak("Volume medium par set kar diya.")
    except Exception as e:
        print(f"Volume error: {e}")
        speak("Volume change karne mein error aaya.")

def handle_brightness(low):
    try:
        if any(w in low for w in ["full", "zyada", "badha", "max"]):
            subprocess.run(["termux-brightness", "255"])
            speak("Brightness full kar di.")
        elif any(w in low for w in ["kam", "low", "dim"]):
            subprocess.run(["termux-brightness", "50"])
            speak("Brightness kam kar di.")
        else:
            subprocess.run(["termux-brightness", "140"])
            speak("Brightness normal kar di.")
    except Exception as e:
        print(f"Brightness error: {e}")
        speak("Brightness change karne mein error aaya.")

def handle_expense(query, low):
    if any(w in low for w in ["total","kitna hua","hisab batao","kharcha batao","summary","dikhao"]):
        if not os.path.exists(EXPENSE_FILE):
            speak("Abhi koi kharcha save nahi hai, Rajababu."); return
        t,ls=0,[]
        for l in open(EXPENSE_FILE,encoding="utf-8"):
            l=l.strip()
            if l:
                ls.append(l); m=re.search(r"(\d+)",l.split("|")[-1])
                if m: t+=int(m.group(1))
        speak(f"Total kharcha {t} rupaye hai. Aakhiri entry: {ls[-1] if ls else None}.")
    else:
        ns=re.findall(r"\d+",query)
        if not ns: speak("Kitne rupaye ka kharcha likhna hai?"); return
        amt=int(ns[0])
        it=re.sub(r"\d+","",clean_query(query,["rupaye","rupees","rs","kharcha","hisab","likho","add","jodo","ke","ka","रुपये","खर्चा","हिसाब"])).strip() or "Other"
        open(EXPENSE_FILE,"a",encoding="utf-8").write(f"[{datetime.datetime.now().strftime("%d-%m %I:%M %p")}] {it} | {amt}\n")
        speak(f"Hisab mein {amt} rupaye ({it}) likh liya, Rajababu.")


def get_budget():
    if os.path.exists(BUDGET_FILE):
        try:
            return int(open(BUDGET_FILE,encoding="utf-8").read().strip())
        except Exception:
            pass
    return 0

def handle_budget(query):
    ns=re.findall(r"\d+",query)
    if not ns:
        b=get_budget()
        speak(f"Abhi aapka budget {b} rupaye set hai, Rajababu." if b else "Abhi koi budget set nahi hai.")
        return
    amt=int(ns[0])
    open(BUDGET_FILE,"w",encoding="utf-8").write(str(amt))
    speak(f"Monthly budget {amt} rupaye set kar diya, Rajababu.")

def get_total_expense():
    if not os.path.exists(EXPENSE_FILE):
        return 0
    t=0
    for l in open(EXPENSE_FILE,encoding="utf-8"):
        l=l.strip()
        if l:
            m=re.search(r"(\d+)",l.split("|")[-1])
            if m: t+=int(m.group(1))
    return t

def launch_app(low):
    apps={
        "camera":"com.android.camera",
        "कैमरा":"com.android.camera",
        "settings":"com.android.settings",
        "सेटिंग":"com.android.settings",
        "calculator":"com.google.android.calculator",
        "कैलकुलेटर":"com.google.android.calculator",
        "gallery":"com.google.android.apps.photos",
        "गैलरी":"com.google.android.apps.photos",
        "free fire":"com.dts.freefireth",
        "freefire":"com.dts.freefireth",
        "फ्री फायर":"com.dts.freefireth"
    }
    for k,pkg in apps.items():
        if k in low:
            speak(f"{k} khol rahi hoon.")
            subprocess.run(["monkey","-p",pkg,"-c","android.intent.category.LAUNCHER","1"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            return True
    return False

def handle_volume_step(low):
    try:
        res=subprocess.run(["termux-volume"],capture_output=True,text=True,timeout=5)
        data=json.loads(res.stdout)
        cur=next((x["volume"] for x in data if x.get("stream")=="music"),8)
        if any(w in low for w in ["badha","zyada","up","tez","ऊपर","बढ़ा"]):
            nv=min(15,cur+2)
            subprocess.run(["termux-volume","music",str(nv)])
            speak(f"Volume badha kar {nv} kar diya.")
        elif any(w in low for w in ["kam","down","dheere","कम","नीचे"]):
            nv=max(0,cur-2)
            subprocess.run(["termux-volume","music",str(nv)])
            speak(f"Volume kam kar ke {nv} kar diya.")
        else:
            return False
        return True
    except Exception:
        return False

def telegram_loop():
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    offset=0
    while True:
        try:
            url=f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates?offset={offset}&timeout=10"
            data=json.loads(urllib.request.urlopen(url,timeout=15).read().decode())
            for u in data.get("result",[]):
                offset=u["update_id"]+1
                msg=u.get("message",{})
                if str(msg.get("chat",{}).get("id"))!=str(TELEGRAM_CHAT_ID):
                    continue
                txt=msg.get("text","").strip()
                def send_tg(reply):
                    ru=f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage?chat_id={TELEGRAM_CHAT_ID}&text={urllib.parse.quote(reply)}"
                    urllib.request.urlopen(ru,timeout=10)
                if txt=="/battery":
                    r=json.loads(subprocess.run(["termux-battery-status"],capture_output=True,text=True).stdout)
                    send_tg(f"Battery: {r.get("percentage")}% ({r.get("status")})")
                elif txt=="/location":
                    r=json.loads(subprocess.run(["termux-location"],capture_output=True,text=True,timeout=15).stdout)
                    send_tg(f"https://www.google.com/maps?q={r.get("latitude")},{r.get("longitude")}")
                elif txt.startswith("/say "):
                    speak(txt[5:])
                    send_tg("Bol diya!")
                elif txt=="/photo":
                    fn=os.path.expanduser(f"~/arya_tg_{int(time.time())}.jpg")
                    subprocess.run(["termux-camera-photo","-c","0",fn],timeout=10)
                    if os.path.exists(fn):
                        subprocess.run(["curl","-s","-X","POST",f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto","-F",f"chat_id={TELEGRAM_CHAT_ID}","-F",f"photo=@{fn}"],stdout=subprocess.DEVNULL)
                        os.remove(fn)
                    else:
                        send_tg("Photo lene mein dikkat aayi.")
                elif txt=="/backup":
                    send_telegram_backup()
                    send_tg("Backup files bhej di gayi!")
                elif txt=="/alarm":
                    subprocess.run(["termux-volume","music","15"])
                    fn=os.path.expanduser(f"~/arya_intruder_{int(time.time())}.jpg")
                    subprocess.run(["termux-camera-photo","-c","1",fn],timeout=10)
                    speak("Alert! Security alarm baj raha hai!")
                    if os.path.exists(fn):
                        subprocess.run(["curl","-s","-X","POST",f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto","-F",f"chat_id={TELEGRAM_CHAT_ID}","-F",f"photo=@{fn}"],stdout=subprocess.DEVNULL)
                        os.remove(fn)
                    send_tg("Alarm trigger hua aur front photo bhej di gayi!")
        except Exception:
            time.sleep(5)



def load_facts():
    if os.path.exists(FACTS_FILE):
        try:
            with open(FACTS_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []

def save_fact(fact_text):
    facts = load_facts()
    facts.append(fact_text.strip())
    with open(FACTS_FILE, "w", encoding="utf-8") as f:
        json.dump(facts, f, ensure_ascii=False, indent=2)

def handle_facts(query, low):
    if any(w in low for w in ["yaad rakhna", "remember", "save fact", "याद रखना"]):
        fact = re.sub(r".*(yaad rakhna|remember|save fact|याद रखना)", "", query, flags=re.IGNORECASE).strip(" ,.:-")
        if fact:
            save_fact(fact)
            speak(f"Hamesha ke liye yaad rakh liya: {fact}")
        else:
            speak("Kya yaad rakhna hai, Rajababu?")
        return True
    elif any(w in low for w in ["kya yaad hai", "meri facts", "saved facts", "क्या याद है"]):
        facts = load_facts()
        if facts:
            speak("Mujhe ye baatein yaad hain: " + ". ".join(facts[-5:]))
        else:
            speak("Abhi koi permanent fact save nahi hai.")
        return True
    return False

def send_telegram_backup():
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        speak("Telegram set nahi hai, backup nahi bhej sakti.")
        return
    files = [EXPENSE_FILE, BUDGET_FILE, FACTS_FILE, os.path.expanduser("~/arya_notes.txt")]
    sent = 0
    for fp in files:
        if os.path.exists(fp):
            subprocess.run([
                "curl", "-s", "-X", "POST",
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument",
                "-F", f"chat_id={TELEGRAM_CHAT_ID}",
                "-F", f"document=@{fp}"
            ], stdout=subprocess.DEVNULL)
            sent += 1
    speak(f"Telegram par {sent} backup files bhej di hain, Rajababu.")

def handle_whatsapp(query):
    digits = "".join(re.findall(r"\d+", query))
    if len(digits) < 10:
        speak("WhatsApp bhejne ke liye 10 digit ka number bhi boliye.")
        return
    num = "91" + digits[-10:]
    msg = re.sub(r".*(whatsapp|मैसेज|message|bhejo|karo)", "", query, flags=re.IGNORECASE).strip(" ,.:-")
    url = f"https://wa.me/{num}?text={urllib.parse.quote(msg)}"
    speak(f"WhatsApp chat khol rahi hoon.")
    subprocess.run(["termux-open-url", url])

def check_internet():
    try:
        t0 = time.time()
        urllib.request.urlopen("https://www.google.com", timeout=5)
        ms = int((time.time() - t0) * 1000)
        speak(f"Internet sahi chal raha hai, ping lagbhag {ms} milliseconds hai.")
    except Exception:
        speak("Internet connect nahi ho pa raha hai, Rajababu.")


def handle_morning_briefing():
    now = datetime.datetime.now()
    date_str = now.strftime("%d %B %Y")
    time_str = now.strftime("%I:%M %p")
    try:
        b = json.loads(subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=3).stdout).get("percentage", "?")
    except Exception:
        b = "?"
    total = get_total_expense()
    rem_count = len(REMINDERS) if "REMINDERS" in globals() else 0
    speak(f"Good morning Rajababu! Aaj {date_str} hai aur abhi {time_str} baje hain. Battery {b} percent hai. Aapka total kharcha {total} rupaye hai aur {rem_count} reminders set hain.")

def handle_gaming_mode():
    speak("Gaming mode on kar rahi hoon! Volume badha kar Free Fire khol rahi hoon.")
    subprocess.run(["termux-volume", "music", "13"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["monkey", "-p", "com.dts.freefireth", "-c", "android.intent.category.LAUNCHER", "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["monkey", "-p", "com.dts.freefiremax", "-c", "android.intent.category.LAUNCHER", "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def handle_diary(query, low):
    if any(w in low for w in ["diary mein likho", "diary likho", "डायरी में लिखो", "डायरी लिखो"]):
        entry = re.sub(r".*(diary mein likho|diary likho|डायरी में लिखो|डायरी लिखो)", "", query, flags=re.IGNORECASE).strip(" ,.:-")
        if not entry:
            speak("Diary mein kya likhna hai, Rajababu?")
            return True
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        with open(DIARY_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {entry}\n")
        speak("Diary mein save kar diya, Rajababu.")
        return True
    elif any(w in low for w in ["purani diary", "diary padho", "डायरी पढ़ो", "पुरानी डायरी"]):
        if os.path.exists(DIARY_FILE):
            with open(DIARY_FILE, encoding="utf-8") as f:
                lines = [ln.strip() for ln in f if ln.strip()]
            if lines:
                speak("Aakhiri diary entry hai: " + lines[-1])
            else:
                speak("Diary abhi khali hai.")
        else:
            speak("Abhi koi diary entry save nahi hai.")
        return True
    return False

def handle_quick_math(query):
    # Basic voice math like "1500 ka 18 percent" or "25 + 40"
    m_pct = re.search(r"(\d+(?:\.\d+)?)\s*(?:ka|of)\s*(\d+(?:\.\d+)?)\s*(?:percent|%)", query, flags=re.IGNORECASE)
    if m_pct:
        base, pct = float(m_pct.group(1)), float(m_pct.group(2))
        ans = (base * pct) / 100
        speak(f"{base} ka {pct} percent {ans:g} hota hai.")
        return True
    m_expr = re.search(r"(\d+(?:\.\d+)?)\s*([+\-*/x×])\s*(\d+(?:\.\d+)?)", query)
    if m_expr:
        a, op, b = float(m_expr.group(1)), m_expr.group(2), float(m_expr.group(3))
        if op in ("x", "×", "*"): ans = a * b
        elif op == "+": ans = a + b
        elif op == "-": ans = a - b
        elif op == "/": ans = a / b if b != 0 else 0
        else: return False
        speak(f"Iska jawab {ans:g} hai.")
        return True
    return False

def send_arya_notification():
    subprocess.run([
        "termux-notification",
        "--id", "arya_pro",
        "--title", "Arya PRO Active",
        "--content", "Background mein ready hoon, Rajababu!"
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def handle_phone_health():
    try:
        df_out = subprocess.run(["df", "-h", "/data"], capture_output=True, text=True, timeout=3).stdout.strip().splitlines()
        free_str = "pata nahi chala"
        if len(df_out) >= 2:
            parts = df_out[1].split()
            if len(parts) >= 4:
                free_str = f"{parts[3]} khali hai"
        mem_out = subprocess.run(["free", "-m"], capture_output=True, text=True, timeout=3).stdout.strip().splitlines()
        ram_str = "pata nahi chala"
        if len(mem_out) >= 2:
            mparts = mem_out[1].split()
            if len(mparts) >= 7:
                ram_str = f"{mparts[6]} MB available hai"
            elif len(mparts) >= 4:
                ram_str = f"{mparts[3]} MB free hai"
        speak(f"Phone health report: Storage {free_str}, aur RAM mein {ram_str}.")
    except Exception as e:
        print(f"Health error: {e}")
        speak("Phone status check karne mein dikkat aayi.")

def handle_image_prompt(query):
    topic = re.sub(r".*(prompt likho|wallpaper idea|image prompt|प्रॉम्प्ट लिखो)", "", query, flags=re.IGNORECASE).strip(" ,.:-")
    if not topic:
        speak("Kis topic par AI image prompt banana hai, Rajababu?")
        return
    speak("Cinematic AI prompt bana rahi hoon.")
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"Write one detailed, cinematic English AI image generation prompt for: {topic}. Include lighting, camera angle, and style. Output only the prompt."
        )
        prompt_text = response.text.strip()
        subprocess.run(["termux-clipboard-set", prompt_text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            ru = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage?chat_id={TELEGRAM_CHAT_ID}&text={urllib.parse.quote('AI Image Prompt:\n' + prompt_text)}"
            urllib.request.urlopen(ru, timeout=8)
        speak("Prompt clipboard aur Telegram par bhej diya hai!")
    except Exception as e:
        print(f"Prompt error: {e}")
        speak("Prompt banane mein thodi dikkat aayi.")

def handle_focus_timer(query):
    m = re.search(r"(\d+)", query)
    mins = int(m.group(1)) if m else 25
    speak(f"{mins} minute ka focus mode shuru kar diya. Kaam par dhyan dein, Rajababu!")
    def _timer():
        time.sleep(mins * 60)
        speak(f"Rajababu, {mins} minute ho gaye! Ab thoda break le lo.")
    threading.Thread(target=_timer, daemon=True).start()

def charging_monitor():
    last_status = None
    full_alerted = False
    while True:
        try:
            out = subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=5).stdout
            data = json.loads(out)
            pct = data.get("percentage", 50)
            status = data.get("status", "UNKNOWN")
            if last_status is not None and status != last_status:
                if status == "CHARGING":
                    speak(f"Phone charge ho raha hai, battery {pct} percent hai.")
                    full_alerted = False
                elif status == "DISCHARGING":
                    speak(f"Charger hata diya gaya hai, battery {pct} percent hai.")
                    full_alerted = False
            if pct >= 100 and status in ("CHARGING", "FULL") and not full_alerted:
                speak("Rajababu, battery full ho gayi hai, charger nikaal lo!")
                full_alerted = True
            last_status = status
        except Exception:
            pass
        time.sleep(45)


LOGS_DIR = os.path.expanduser("~/arya_logs")
os.makedirs(LOGS_DIR, exist_ok=True)

def log_chat(role, text):
    try:
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        with open(os.path.join(LOGS_DIR, f"{today}.txt"), "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {role}: {text}\n")
    except Exception:
        pass

def handle_voice_call(query):
    name = re.sub(r".*(call lagao|call karo|call|कॉल लगाओ|कॉल करो)", "", query, flags=re.IGNORECASE).strip(" ,.:-")
    name = re.sub(r"\b(ko|to|को)\b", "", name, flags=re.IGNORECASE).strip()
    if not name:
        speak("Kisko call lagana hai, Rajababu?")
        return
    digits = "".join(re.findall(r"\d+", name))
    if len(digits) >= 10:
        speak(f"{digits[:10]} par call laga rahi hoon.")
        subprocess.run(["termux-telephony-call", digits[:10]])
        return
    try:
        out = subprocess.run(["termux-contact-list"], capture_output=True, text=True, timeout=6).stdout
        contacts = json.loads(out)
        for ct in contacts:
            cname = ct.get("name", "")
            num = ct.get("number", "")
            if name.lower() in cname.lower() and num:
                speak(f"{cname} ko call laga rahi hoon.")
                subprocess.run(["termux-telephony-call", num])
                return
        speak(f"Contacts mein {name} nahi mila.")
    except Exception as e:
        print(f"Call error: {e}")
        speak("Contact read karne mein dikkat aayi. Termux:API permission check karein.")

def handle_live_translate(query):
    target = "English"
    for lang in ["english", "hindi", "bhojpuri", "spanish", "french", "japanese"]:
        if lang in query.lower():
            target = lang.capitalize()
            break
    text = re.sub(r".*(translate karo|mein bolo|translate|अनुवाद करो|में बोलो)", "", query, flags=re.IGNORECASE).strip(" ,.:-")
    if not text:
        speak(f"{target} mein kya translate karna hai?")
        return
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"Translate the following into {target}. Output only the translation: {text}"
        )
        ans = response.text.strip()
        subprocess.run(["termux-clipboard-set", ans], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        speak(ans)
    except Exception as e:
        print(f"Translate error: {e}")
        speak("Translate karne mein dikkat aayi.")

def handle_offline_fallback(low):
    if "time" in low or "samay" in low or "baje" in low:
        speak(f"Abhi {datetime.datetime.now().strftime('%I:%M %p')} baje hain.")
        return True
    elif "battery" in low:
        try:
            b = json.loads(subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=3).stdout).get("percentage", "?")
            speak(f"Battery {b} percent hai.")
        except Exception:
            speak("Battery status nahi mil paya.")
        return True
    elif "joke" in low or "chutkula" in low:
        speak("Offline joke: Programmer ko neend nahi aati, kyunki uske dimag mein infinite loop chalta rehta hai!")
        return True
    return False


def handle_weather():
    speak("Mausam check kar rahi hoon.")
    try:
        loc_out = subprocess.run(["termux-location", "-p", "network", "-r", "last"], capture_output=True, text=True, timeout=6).stdout
        loc = json.loads(loc_out) if loc_out.strip() else {}
        lat, lon = loc.get("latitude"), loc.get("longitude")
        if lat and lon:
            url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=temperature_2m,wind_speed_10m,precipitation&timezone=auto"
            data = json.loads(urllib.request.urlopen(url, timeout=8).read().decode("utf-8"))
            cur = data.get("current", {})
            temp = cur.get("temperature_2m", "?")
            wind = cur.get("wind_speed_10m", "?")
            rain = cur.get("precipitation", 0)
            rain_msg = "Halki baarish ho rahi hai." if rain and rain > 0 else "Baarish nahi hai."
            speak(f"Abhi temperature {temp} degree Celsius hai, hawa ki speed {wind} kilometer per hour hai. {rain_msg}")
        else:
            speak("Location nahi mil payi. Termux:API location permission on karein.")
    except Exception as e:
        print(f"Weather error: {e}")
        speak("Mausam check karne mein thodi dikkat aayi.")

def handle_good_night():
    speak("Good night Rajababu! Volume low kar rahi hoon. Kal milte hain!")
    subprocess.run(["termux-volume", "music", "3"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if "REMINDERS" in globals() and REMINDERS:
        speak(f"Yaad dilane ke liye, aapke {len(REMINDERS)} reminders set hain.")
    sys.exit(0)

def handle_work_mode():
    speak("Work mode on! Internet check karke 25 minute ka focus timer laga rahi hoon.")
    if "check_internet" in globals():
        check_internet()
    if "handle_focus_timer" in globals():
        handle_focus_timer("25")

def handle_youtube_play(query):
    song = re.sub(r".*(gaana bajao|youtube par chalao|play song|play|गाना बजाओ|यूट्यूब पर चलाओ)", "", query, flags=re.IGNORECASE).strip(" ,.:-")
    if not song:
        speak("Kaun sa gaana ya video chalana hai, Rajababu?")
        return
    speak(f"YouTube par {song} khol rahi hoon.")
    url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(song)}"
    subprocess.run(["termux-open-url", url])


ARYA_PIN = "1234"  # Aap ise apni pasand ke number se badal sakte hain

def verify_pin(query):
    if ARYA_PIN in query:
        return True
    speak("Security check: Kripya apna PIN boliye.")
    try:
        # Listen once for PIN if available
        if "listen" in globals():
            ans = listen()
            if ans and ARYA_PIN in ans:
                return True
    except Exception:
        pass
    speak("Galat PIN! Access deny kar diya gaya hai.")
    return False

def handle_sms_reader(otp_only=False):
    try:
        out = subprocess.run(["termux-sms-list", "-l", "3", "-t", "inbox"], capture_output=True, text=True, timeout=6).stdout
        msgs = json.loads(out) if out.strip() else []
        if not msgs:
            speak("Inbox mein koi naya message nahi mila.")
            return
        if otp_only:
            for m in msgs:
                body = m.get("body", "")
                match = re.search(r"\b(\d{4,8})\b", body)
                if match and any(w in body.lower() for w in ["otp", "code", "verification", "pin", "password"]):
                    otp = match.group(1)
                    subprocess.run(["termux-clipboard-set", otp], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    speak(f"Aapka OTP {otp} hai. Maine ise clipboard par copy kar diya hai.")
                    return
            speak("Pichhle 3 messages mein koi OTP nahi mila.")
        else:
            latest = msgs[0]
            sender = latest.get("number", "Unknown")
            body = latest.get("body", "").replace("\n", " ")[:160]
            speak(f"Aakhiri message {sender} se aaya hai: {body}")
    except Exception as e:
        print(f"SMS error: {e}")
        speak("SMS padhne mein dikkat aayi. Termux:API SMS permission check karein.")


def vibrate(ms=80):
    try:
        subprocess.run(["termux-vibrate", "-d", str(ms)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass

def nightly_summary_monitor():
    last_sent_date = None
    while True:
        try:
            now = datetime.datetime.now()
            today = now.strftime("%Y-%m-%d")
            # Raat 10:00 PM (22:00) par automatic Telegram report
            if now.hour == 22 and now.minute == 0 and last_sent_date != today:
                total = get_total_expense() if "get_total_expense" in globals() else 0
                budget = 0
                if os.path.exists(BUDGET_FILE):
                    try:
                        budget = int(open(BUDGET_FILE, encoding="utf-8").read().strip() or 0)
                    except Exception:
                        budget = 0
                rem = max(0, budget - total) if budget else "Set nahi"
                rem_count = len(REMINDERS) if "REMINDERS" in globals() else 0
                diary_count = 0
                if "DIARY_FILE" in globals() and os.path.exists(DIARY_FILE):
                    with open(DIARY_FILE, encoding="utf-8") as f:
                        diary_count = len([ln for ln in f if today in ln])
                msg = (
                    f"📊 *Arya Nightly Report ({today})*\n"
                    f"• Total Kharcha: Rs. {total}\n"
                    f"• Bacha hua Budget: {rem}\n"
                    f"• Active Reminders: {rem_count}\n"
                    f"• Aaj ki Diary Entries: {diary_count}"
                )
                if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
                    ru = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage?chat_id={TELEGRAM_CHAT_ID}&parse_mode=Markdown&text={urllib.parse.quote(msg)}"
                    urllib.request.urlopen(ru, timeout=8)
                vibrate(150)
                last_sent_date = today
        except Exception:
            pass
        time.sleep(30)


def ask_backup_ai(prompt):
    groq_key = os.environ.get("GROQ_API_KEY", "")
    or_key = os.environ.get("OPENROUTER_API_KEY", "")
    # 1. Try Groq first (ultra fast)
    if groq_key:
        try:
            req = urllib.request.Request(
                "https://api.groq.com/openai/v1/chat/completions",
                data=json.dumps({
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 300
                }).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {groq_key}",
                    "Content-Type": "application/json"
                }
            )
            res = json.loads(urllib.request.urlopen(req, timeout=10).read().decode("utf-8"))
            return res["choices"][0]["message"]["content"].strip()
        except Exception as e:
            print("Groq fallback error:", e)
    # 2. Try OpenRouter next
    if or_key:
        try:
            req = urllib.request.Request(
                "https://openrouter.ai/api/v1/chat/completions",
                data=json.dumps({
                    "model": "deepseek/deepseek-chat",
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 300
                }).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {or_key}",
                    "Content-Type": "application/json"
                }
            )
            res = json.loads(urllib.request.urlopen(req, timeout=12).read().decode("utf-8"))
            return res["choices"][0]["message"]["content"].strip()
        except Exception as e:
            print("OpenRouter fallback error:", e)
    return None


def send_code_backup_telegram():
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        speak("Telegram Bot Token ya Chat ID set nahi hai.")
        return
    try:
        speak("Aapki assistant file Telegram par backup ke liye bhej rahi hoon.")
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument"
        res = subprocess.run([
            "curl", "-s", "-X", "POST", url,
            "-F", f"chat_id={TELEGRAM_CHAT_ID}",
            "-F", f"caption=Arya Code Backup ({ts})",
            "-F", f"document=@{os.path.expanduser('~/assistant.py')}"
        ], capture_output=True, text=True, timeout=20)
        if '"ok":true' in res.stdout:
            speak("Backup Telegram par successfully bhej diya gaya hai!")
        else:
            print("Telegram backup error:", res.stdout)
            speak("Backup bhejne mein dikkat aayi.")
    except Exception as e:
        print("Backup exception:", e)
        speak("Backup send karne mein error aaya.")


def handle_news(limit=3):
    speak("Aaj ki taaza khabrein nikaal rahi hoon.")
    try:
        url = "https://news.google.com/rss?hl=hi&gl=IN&ceid=IN:hi"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        xml_data = urllib.request.urlopen(req, timeout=10).read()
        root = ET.fromstring(xml_data)
        titles = []
        for item in root.findall("./channel/item")[:limit]:
            t = item.findtext("title", "")
            # Source name hata kar sirf clean headline rakhein
            if " - " in t:
                t = t.rsplit(" - ", 1)[0]
            if t:
                titles.append(t.strip())
        if titles:
            speak(f"Aaj ki top {len(titles)} khabrein hain: " + ". ".join(titles))
        else:
            speak("Abhi news headlines nahi mil payi.")
    except Exception as e:
        print("News RSS error:", e)
        speak("News check karne mein thodi dikkat aayi.")

def handle_good_morning():
    now = datetime.datetime.now()
    dt_str = now.strftime("%A, %d %B %Y")
    tm_str = now.strftime("%I:%M %p")
    speak(f"Good morning Rajababu! Aaj {dt_str} hai aur abhi {tm_str} baj rahe hain.")
    # Battery status
    try:
        bat_out = subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=5).stdout
        bat = json.loads(bat_out) if bat_out.strip() else {}
        if "percentage" in bat:
            speak(f"Aapke phone ki battery {bat['percentage']} percent hai.")
    except Exception:
        pass
    # Weather briefing
    if "handle_weather" in globals():
        handle_weather()
    # Reminders count
    if "REMINDERS" in globals() and REMINDERS:
        speak(f"Aapke {len(REMINDERS)} reminders set hain.")
    # Top 3 Live News
    handle_news(limit=3)


def sync_expense_to_supabase(item, amount):
    import os, json, urllib.request, datetime
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_KEY")
    if not url or not key:
        return False
    try:
        payload = {
            "item": item,
            "amount": amount
        }
        headers = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json"
        }
        endpoint = f"{url.rstrip('/')}/rest/v1/arya_expenses"
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers
        )
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception as e:
        print("Supabase sync error:", e)
        return False

def show_dashboard():
    os.system("clear")
    try:
        b = json.loads(subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=3).stdout).get("percentage", "?")
    except Exception:
        b = "?"
    tg_status = "ACTIVE" if (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID) else "OFF"
    print("=" * 45)
    print("      ARYA AI VOICE ASSISTANT (PRO)")
    print("=" * 45)
    print(f" Mode      : {current_mode.upper()}")
    print(f" Battery   : {b}%")
    print(f" Telegram  : {tg_status}")
    print(f" Expense   : Rs. {get_total_expense()} / Budget: Rs. {get_budget()}")
    print("=" * 45 + "\n")

def handle_vision(query):
    fn = os.path.expanduser(f"~/arya_vision_{int(time.time())}.jpg")
    speak("Dekh rahi hoon, camera stable rakhna Rajababu.")
    try:
        subprocess.run(["termux-camera-photo", "-c", "0", fn], timeout=10)
        if not os.path.exists(fn):
            speak("Photo capture nahi ho payi.")
            return
        with open(fn, "rb") as f:
            img_bytes = f.read()
        from google.genai import types
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                f"Is photo mein kya hai? User ka sawaal: {query}. Chhota (1-2 line) aur natural Hindi/Hinglish jawab do."
            ]
        )
        os.remove(fn)
        speak(response.text.strip())
    except Exception as e:
        print(f"Vision error: {e}")
        if os.path.exists(fn):
            os.remove(fn)
        speak("Photo samajhne mein thodi dikkat aayi.")

def handle_reminder(query):
    m = re.search(r"(\d{1,2}):(\d{2})", query)
    if not m:
        speak("Reminder ke liye sahi time boliye, jaise 06:30.")
        return
    hh, mm = int(m.group(1)), int(m.group(2))
    t_str = f"{hh:02d}:{mm:02d}"
    msg = clean_query(query, ["reminder", "yaad", "dilana", "baje", "alarm", "set", "karo", "रिमाइंडर", "याद", "दिलाना"])
    msg = re.sub(r"\d{1,2}:\d{2}", "", msg).strip() or "Aapka scheduled kaam"
    REMINDERS.append((t_str, msg))
    speak(f"{t_str} ke liye reminder set kar diya: {msg}")

def reminder_monitor():
    while True:
        now_str = datetime.datetime.now().strftime("%H:%M")
        for item in list(REMINDERS):
            if item[0] == now_str:
                speak(f"Rajababu! Reminder hai: {item[1]}")
                REMINDERS.remove(item)
        time.sleep(30)

def handle_hisab_report():
    total = get_total_expense()
    budget = get_budget()
    rem = budget - total if budget > 0 else 0
    msg = f"Hisab Report: Total kharcha {total} rupaye hai."
    if budget > 0:
        msg += f" Budget {budget} mein se {rem} rupaye bache hain."
    speak(msg)
    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        try:
            ru = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage?chat_id={TELEGRAM_CHAT_ID}&text={urllib.parse.quote(msg)}"
            urllib.request.urlopen(ru, timeout=8)
        except Exception:
            pass

def handle_notes(query, low):
    if any(w in low for w in ["padho", "sunao", "batao", "read", "show", "kya hai"]):
        if not os.path.exists(NOTES_FILE):
            speak("Abhi koi note save nahi hai, Rajababu.")
            return
        with open(NOTES_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
        if not content:
            speak("Notes file khali hai.")
        else:
            speak("Aapke aakhiri notes hain: " + ". ".join(content.splitlines()[-3:]))
    else:
        note_text = clean_query(query)
        if not note_text:
            speak("Kya note save karun, Rajababu?")
            return
        stamp = datetime.datetime.now().strftime("%d-%m %I:%M %p")
        with open(NOTES_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {note_text}\n")
        speak(f"Note save kar liya: {note_text}")

def handle_clipboard(low):
    try:
        res = subprocess.run(["termux-clipboard-get"], capture_output=True, text=True, timeout=5)
        clip = res.stdout.strip()
        if not clip:
            speak("Clipboard khali hai.")
            return
        if any(w in low for w in ["explain", "samjhao", "short", "bhojpuri", "translate", "anuvad", "hindi"]):
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=f"User instruction: {low}. Text: {clip}. Short (1-2 line) mein jawab do."
            )
            speak(response.text.strip())
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=f"Ise natural Hindi mein translate karo (sirf translation do): {clip}"
            )
            speak(response.text)
        else:
            speak(f"Clipboard mein likha hai: {clip[:200]}")
    except Exception as e:
        print(f"Clipboard error: {e}")
        speak("Clipboard nahi padh pa rahi.")

def get_mode_instruction():
    if current_mode == "gutter":
        return "Abhi GUTTER MODE (full desi savage/roast/bakchod dost mode) ON hai. Halki-phulki masti, desi roast aur bold witty Andaaz mein jawab do (safe raho, koi harmful/hate speech nahi). "
    elif current_mode == "girlfriend":
        return "Abhi GIRLFRIEND MODE ON hai. Tum Rajababu ki sweet, caring, playful aur romantic girlfriend ki tarah baat kar rahi ho. Pyar se 'jaan', 'baby', ya 'Rajababu' bulao. "
    elif current_mode == "funny":
        return "Abhi FUNNY MODE ON hai. Har jawab mein mazaak aur comedy rakho. "
    elif current_mode == "serious":
        return "Abhi SERIOUS MODE ON hai. Seedha, short, smart aur professional jawab do. "
    return "Jawab natural, friendly aur female tone mein do. "

def ask_gemini(user_text):
    global chat_history
    chat_history.append(f"Rajababu: {user_text}")
    if len(chat_history) > 20:
        chat_history = chat_history[-20:]
    context = "\n".join(chat_history[-10:])
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=(
                f"Tumhara naam Arya hai aur user ka naam Rajababu hai. "
                f"{get_mode_instruction()}"
                "Jawab chhota (1-2 lines) rakho. "
                "Agar user kisi cheez ka translation ya kisi topic ki jankari maange to direct jawab do.\n\n"
                f"Pichli baatein:\n{context}\nArya:"
            )
        )
        reply = response.text.strip()
        chat_history.append(f"Arya: {reply}")
        save_memory(chat_history)
        speak(reply)
    except Exception as e:
        print(f"API Error: {e}")
        fb = ask_backup_ai(user_text) if "ask_backup_ai" in globals() else None
        if fb:
            speak(fb)
        else:
            speak("Server par abhi thoda load hai, ek second baad phir try karein.")

def main():
    global USE_ELEVENLABS
    global current_mode
    subprocess.run(["termux-wake-lock"])
    threading.Thread(target=battery_monitor, daemon=True).start()
    show_dashboard()
    threading.Thread(target=telegram_loop, daemon=True).start()

    speak("Main Arya hoon, saare naye upgrades ke saath ready hoon. Kaise madad karun, Rajababu?")
    active_until = time.time() + 30

    try:
        while True:
            is_active = time.time() < active_until
            user_text = listen(active=is_active)
            if not user_text:
                continue

            vibrate(60)
            print(f"Aap: {user_text}")
            log_chat("Aap", user_text)
            low = user_text.lower()

            if any(w in low for w in ["exit", "band ho", "tum off", "so jao", "bye", "अलविदा"]) or ("band karo" in low and "torch" not in low and "light" not in low and "mode" not in low and "gaana" not in low and "music" not in low):
                stop_background_music()
                speak("Theek hai Rajababu, band kar rahi hoon. Bye!")
                break

            has_wake = any(w in low for w in WAKE_WORDS)
            if not is_active and not has_wake:
                print("[Sleep mode: 'Arya' nahi mila, ignore kar rahi hoon]")
                continue

            active_until = time.time() + 30

            # 0. Mood / Mode Switching
            if "gutter" in low or "गटर" in low or "roast mode" in low or "savage" in low:
                current_mode = "gutter"
                speak("Gutter mode ON ho gaya! Ab batao Rajababu, kiski band bajani hai?")
            elif any(w in low for w in ["girlfriend mode", "gf mode", "gf mod", "girlfriend mod", "gf", "girlfriend", "गर्लफ्रेंड", "romantic mode"]):
                current_mode = "girlfriend"
                speak("Girlfriend mode ON ho gaya! Aao jaan, batao aaj ka din kaisa raha?")
            elif "funny mode" in low or "comedy mode" in low:
                current_mode = "funny"
                speak("Funny mode ON! Ab hansi nahi rukegi.")
            elif "serious mode" in low:
                current_mode = "serious"
                speak("Serious mode ON. Boliye kya kaam hai.")
            elif "normal mode" in low:
                current_mode = "normal"
                speak("Normal mode par wapas aa gayi hoon.")
            # 1. Study / Work Mode Shortcut
            elif any(w in low for w in ["study mode", "work mode", "padhai mode", "kaam ka mode"]):
                current_mode = "serious"
                subprocess.run(["termux-brightness", "140"])
                speak("Study aur work mode ON. Brightness normal kar di aur serious mode active hai.")
            # 2. Good Morning Routine
            elif any(w in low for w in ["good morning", "suprabhat", "गुड मॉर्निंग"]):
                handle_good_morning()
            # 3. Stop Background Music
            elif any(w in low for w in ["gaana roko", "music band", "stop music", "gaana band", "song stop", "गाना रोको"]):
                stop_background_music()
            # 4. Wi-Fi & IP Info
            elif any(w in low for w in ["ip address", "wifi", "wi-fi", "वाई-फाई", "आईपी"]):
                handle_wifi_info()
            # 5. Torch / Flashlight
            elif any(w in low for w in ["torch", "flashlight", "टॉर्च", "light"]):
                handle_torch(low)
            # 6. Battery
            elif any(w in low for w in ["battery", "बैटरी", "charge"]):
                handle_battery()
            # 7. Volume
            elif any(w in low for w in ["volume", "awaaz", "sound", "वॉल्यूम"]):
                handle_volume(low)
            # 8. Brightness
            elif any(w in low for w in ["brightness", "ब्राइटनेस", "roshni"]):
                handle_brightness(low)
            # 9. Timer
            elif "timer" in low or "टाइमर" in low or "alarm" in low:
                handle_timer(user_text)
            # 10. Call / Contact
            elif any(w in low for w in ["call", "कॉल", "dial"]):
                handle_call(user_text)
            # 11. SMS (Send & Read)
            elif any(w in low for w in ["sms bhejo", "message bhejo", "send sms", "मैसेज भेजो"]):
                handle_send_sms(user_text)
            elif any(w in low for w in ["sms", "message padho", "aakhiri message"]):
                handle_sms()
            # 12. Location
            elif any(w in low for w in ["location", "kahan hoon", "लोकेशन"]):
                handle_location()
            # 12b. Vision Mode (Camera se dekh kar batana)
            elif any(w in low for w in ["dekho", "samne kya hai", "kya dikh raha", "scan karo", "देखो", "सामने क्या है"]):
                handle_vision(user_text)
            # 12c. Scheduled Reminder
            elif any(w in low for w in ["reminder", "yaad dilana", "रिमाइंडर", "याद दिलाना"]):
                handle_reminder(user_text)
            # 12d. Hisab Report
            elif any(w in low for w in ["hisab report", "monthly report", "kharcha report", "हिसाब रिपोर्ट"]):
                handle_hisab_report()
            # 13. Camera / Selfie
            elif any(w in low for w in ["selfie", "photo", "camera", "सेल्फी", "फोटो"]):
                handle_camera(low)
            # 14. Time / Date
            elif any(w in low for w in ["time", "samay", "kitne baje", "baje", "date", "tarikh", "din"]):
                tell_time_date(low)
            # 15. Weather
            elif any(w in low for w in ["weather", "mausam", "मौसम", "temperature", "barish"]):
                get_weather()
            # 16. News
            elif any(w in low for w in ["news", "khabar", "समाचार", "headlines"]):
                get_news()
            elif any(w in low for w in ["hisab","kharcha","rupaye","rupees","expense","हिसाब","खर्चा","रुपये"]):
                handle_expense(user_text, low)
            # 17. Notes
            elif any(w in low for w in ["note", "नोट", "yaad rakhna", "remember"]):
                handle_notes(user_text, low)
            # 18. Clipboard / Translate
            elif any(w in low for w in ["clipboard", "copy kiya", "translate", "anuvad"]):
                handle_clipboard(low)
            # 19. Apps
            elif any(w in low for w in ["whatsapp", "व्हाट्सएप", "what's app"]):
                speak("WhatsApp khol rahi hoon.")
                subprocess.run(["termux-open-url", "whatsapp://send"])
                input("\n[WhatsApp khul gaya... Dobara sunne ke liye Enter dabayein] ")
            elif "instagram" in low or "insta" in low:
                speak("Instagram khol rahi hoon.")
                subprocess.run(["termux-open-url", "instagram://"])
                input("\n[Instagram khul gaya... Dobara sunne ke liye Enter dabayein] ")
            elif "telegram" in low:
                speak("Telegram khol rahi hoon.")
                subprocess.run(["termux-open-url", "tg://"])
                input("\n[Telegram khul gaya... Dobara sunne ke liye Enter dabayein] ")
            elif any(w in low for w in ["maps", "map", "rasta", "navigation"]):
                q = urllib.parse.quote(clean_query(user_text))
                speak("Google Maps khol rahi hoon.")
                subprocess.run(["termux-open-url", f"https://www.google.com/maps/search/{q}"])
                input("\n[Maps khul gaya... Dobara sunne ke liye Enter dabayein] ")
            elif "google" in low or "search" in low:
                q = urllib.parse.quote(clean_query(user_text))
                speak("Google par search kar rahi hoon.")
                subprocess.run(["termux-open-url", f"https://www.google.com/search?q={q}"])
                input("\n[Search khul gaya... Dobara sunne ke liye Enter dabayein] ")
            # 20. Background Audio Music
            elif any(w in low for w in ["background", "बैकग्राउंड", "audio"]):
                play_background_music(user_text)
            # 21. YouTube App
            elif any(word in low for word in ["youtube", "यूट्यूब", "u tube", "utube"]):
                open_youtube(user_text)
            # 22. Gemini AI Chat (includes live Q&A & translation)
            else:
                if any(w in low for w in ["backup", "data backup", "code backup", "file backup", "बैकअप"]):
                    send_code_backup_telegram()
                    continue
                ask_gemini(user_text)

            active_until = time.time() + 30
    finally:
        stop_background_music(silent=True)
        subprocess.run(["termux-wake-unlock"])


# --- ARYA CLOUD OVERRIDES ---
def handle_hisab_report():
    try:
        today_total = arya_cloud.get_total("today")
        month_total = arya_cloud.get_total("month")
        speak(f"Aaj ka total kharcha {today_total:.0f} rupaye hai, aur is mahine ka total {month_total:.0f} rupaye hai.")
    except Exception as e:
        speak(f"Report laane mein dikkat aayi: {e}")

def handle_expense(user_text, low):
    if "delete" in low or any(w in low for w in ["last", "pichla", "aakhri", "hatao"]):
        ok, reply = arya_cloud.delete_last_expense()
        speak(reply)
        return
    if "total" in low or "kitna" in low:
        if any(k in low for k in ["month", "mahine", "mahina"]):
            total = arya_cloud.get_total("month")
            speak(f"Is mahine ka total kharcha {total:.0f} rupaye hai.")
        else:
            total = arya_cloud.get_total("today")
            speak(f"Aaj ka total kharcha {total:.0f} rupaye hai.")
        return
    match = re.search(r"(\d+(?:\.\d+)?)", low)
    if match:
        amount = float(match.group(1))
        item = re.sub(r"\d+(?:\.\d+)?", "", low)
        for w in ["hisab", "kharcha", "expense", "spent", "add karo", "save karo", "rs", "rupees", "rupaye", "ka", "ki", "ke", "हिसाब", "खर्चा", "रुपये"]:
            item = item.replace(w, "")
        item = item.strip().title() or "General Item"
        ok, reply = arya_cloud.add_expense(item, amount)
        speak(reply)
    else:
        speak("Amount samajh nahi aaya, dubara boliye.")

def handle_notes(user_text, low):
    note_text = user_text
    for w in ["note save karo", "note likho", "note add karo", "yaad rakhna", "remember", "note", "नोट"]:
        note_text = re.sub(re.escape(w), "", note_text, flags=re.IGNORECASE)
    note_text = note_text.strip()
    if note_text:
        ok, reply = arya_cloud.add_note(note_text)
        speak(reply)
    else:
        speak("Kya note save karna hai, woh bhi boliye.")
# --- END ARYA CLOUD OVERRIDES ---

if __name__ == "__main__":
    main()
import json as _json
HTML_UI = """<!DOCTYPE html>
<html lang="hi">
<head>
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#0b1220">
<script>
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js');
  }
</script>

<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Arya AI Assistant</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, sans-serif; }
  body { background: #0f172a; color: #f8fafc; display: flex; flex-direction: column; height: 100vh; }
  header { background: #1e293b; padding: 12px 16px; display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #334155; }
  .title { display: flex; align-items: center; gap: 8px; font-weight: 600; font-size: 16px; }
  .dot { width: 10px; height: 10px; background: #22c55e; border-radius: 50%; }
  .tts-btn { background: #334155; color: #f8fafc; border: none; padding: 6px 10px; border-radius: 8px; font-size: 13px; cursor: pointer; }
  .tts-btn.on { background: #2563eb; }
  .modes { background: #1e293b; padding: 8px 12px; display: flex; gap: 6px; overflow-x: auto; border-bottom: 1px solid #334155; }
  .mode-btn { background: #0f172a; color: #cbd5e1; border: 1px solid #334155; padding: 5px 12px; border-radius: 16px; font-size: 12px; cursor: pointer; white-space: nowrap; }
  .mode-btn.active { background: #3b82f6; color: #fff; border-color: #3b82f6; }
  #chat { flex: 1; overflow-y: auto; padding: 16px; display: flex; flex-direction: column; gap: 10px; }
  .msg { max-width: 82%; padding: 10px 14px; border-radius: 14px; font-size: 14px; line-height: 1.45; word-wrap: break-word; }
  .user { align-self: flex-end; background: #2563eb; color: #fff; border-bottom-right-radius: 4px; }
  .bot { align-self: flex-start; background: #1e293b; color: #f1f5f9; border-bottom-left-radius: 4px; border: 1px solid #334155; }
  form { display: flex; padding: 10px; gap: 8px; background: #1e293b; border-top: 1px solid #334155; align-items: center; }
  input { flex: 1; padding: 11px 14px; border-radius: 20px; border: 1px solid #334155; background: #0f172a; color: #f8fafc; font-size: 14px; outline: none; }
  button.icon-btn { width: 42px; height: 42px; border-radius: 50%; border: none; background: #334155; color: #fff; font-size: 18px; cursor: pointer; display: flex; align-items: center; justify-content: center; }
  button.icon-btn.listening { background: #ef4444; animation: pulse 1s infinite; }
  button#send { padding: 0 18px; height: 42px; border-radius: 20px; border: none; background: #2563eb; color: #fff; font-weight: 600; cursor: pointer; }
  button:disabled { opacity: 0.6; }
  @keyframes pulse { 0% { opacity: 1; } 50% { opacity: 0.5; } 100% { opacity: 1; } }
</style>
</head>
<body>
<header>
  <div class="title"><div class="dot"></div>Arya AI Assistant</div>
  <button id="ttsToggle" class="tts-btn on" type="button">🔊 Voice ON</button>
</header>
<div class="modes">
  <button class="mode-btn active" data-mode="normal">Normal</button>
  <button class="mode-btn" data-mode="funny">Funny</button>
  <button class="mode-btn" data-mode="serious">Serious</button>
  <button class="mode-btn" data-mode="girlfriend">Girlfriend</button>
</div>
<div id="chat">
  <div class="msg bot">Namaste! Main Arya hoon. Bataiye, kya madad karoon?</div>
</div>
<form id="form">
  <button type="button" id="micBtn" class="icon-btn" title="Bolkar message bhejein">🎤</button>
  <input id="inp" type="text" placeholder="Message likhein ya mic dabayein..." autocomplete="off">
  <button id="send" type="submit">Send</button>
</form>
<script>
  const chat = document.getElementById('chat');
  const form = document.getElementById('form');
  const inp = document.getElementById('inp');
  const btn = document.getElementById('send');
  const micBtn = document.getElementById('micBtn');
  const ttsToggle = document.getElementById('ttsToggle');
  let voiceEnabled = true;

  function addMsg(text, cls) {
    const d = document.createElement('div');
    d.className = 'msg ' + cls;
    d.textContent = text;
    chat.appendChild(d);
    chat.scrollTop = chat.scrollHeight;
  }

  function speakText(text) {
    if (!voiceEnabled || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'hi-IN';
    u.rate = 1.0;
    window.speechSynthesis.speak(u);
  }

  ttsToggle.addEventListener('click', () => {
    voiceEnabled = !voiceEnabled;
    ttsToggle.textContent = voiceEnabled ? '🔊 Voice ON' : '🔇 Voice OFF';
    ttsToggle.classList.toggle('on', voiceEnabled);
    if (!voiceEnabled && 'speechSynthesis' in window) window.speechSynthesis.cancel();
  });

  document.querySelectorAll('.mode-btn').forEach(b => {
    b.addEventListener('click', () => {
      document.querySelectorAll('.mode-btn').forEach(x => x.classList.remove('active'));
      b.classList.add('active');
      const m = b.getAttribute('data-mode');
      sendMessage(m + ' mode on karo');
    });
  });

  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SpeechRec) {
    const rec = new SpeechRec();
    rec.lang = 'hi-IN';
    rec.interimResults = false;
    micBtn.addEventListener('click', () => {
      micBtn.classList.add('listening');
      rec.start();
    });
    rec.onresult = (e) => {
      const text = e.results[0][0].transcript;
      inp.value = text;
      micBtn.classList.remove('listening');
      sendMessage(text);
    };
    rec.onerror = () => micBtn.classList.remove('listening');
    rec.onend = () => micBtn.classList.remove('listening');
  } else {
    micBtn.style.display = 'none';
  }

  async function sendMessage(q) {
    if (!q) return;
    addMsg(q, 'user');
    inp.value = '';
    btn.disabled = true;
    try {
      const res = await fetch('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: q })
      });
      const data = await res.json();
      const reply = data.reply || 'Koi jawab nahi mila.';
      addMsg(reply, 'bot');
      speakText(reply);
    } catch (err) {
      addMsg('Connection error: server se sampark nahi ho paya.', 'bot');
    } finally {
      btn.disabled = false;
      inp.focus();
    }
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    sendMessage(inp.value.trim());
  });
</script>
</body>
</html>"""HTML_UI = """<!DOCTYPE html>
<html lang="hi">
<head>
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#0b0614">
<script>
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js');
  }
</script>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Arya AI Assistant</title>
<style>
  :root {
    --bg: #080510;
    --card: #140f24;
    --card-border: #2a1f45;
    --neon: #a855f7;
    --neon2: #ec4899;
    --cyan: #38bdf8;
    --text: #f8fafc;
    --muted: #94a3b8;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; -webkit-tap-highlight-color: transparent; }
  body { background: radial-gradient(circle at top, #1d1035 0%, var(--bg) 55%); color: var(--text); height: 100vh; display: flex; flex-direction: column; overflow: hidden; }

  /* Header */
  header { padding: 14px 18px; display: flex; align-items: center; justify-content: space-between; z-index: 10; }
  .brand { text-align: center; flex: 1; }
  .brand h1 { font-size: 20px; letter-spacing: 3px; font-weight: 800; background: linear-gradient(90deg, #fff, #c084fc); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .brand span { font-size: 9px; letter-spacing: 2px; color: var(--muted); display: block; margin-top: 2px; }
  .top-btn { width: 38px; height: 38px; border-radius: 12px; background: var(--card); border: 1px solid var(--card-border); color: #fff; display: flex; align-items: center; justify-content: center; font-size: 16px; cursor: pointer; }

  /* Views */
  .view { display: none; flex: 1; overflow-y: auto; padding: 0 16px 90px; flex-direction: column; }
  .view.active { display: flex; }

  /* Home View */
  .hero { display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 20px 0 10px; position: relative; }
  .hero-badge { position: absolute; top: 8px; right: 10px; font-size: 11px; color: #e9d5ff; font-style: italic; opacity: 0.85; text-align: right; }
  .hero-greet { position: absolute; top: 8px; left: 10px; font-size: 12px; color: #f5d0fe; font-style: italic; opacity: 0.9; }
  .mic-ring {
    width: 158px; height: 158px; border-radius: 50%;
    padding: 5px;
    background: conic-gradient(from 0deg, var(--neon), var(--neon2), var(--cyan), var(--neon));
    box-shadow: 0 0 38px rgba(168,85,247,0.45), 0 0 18px rgba(236,72,153,0.3);
    display: flex; align-items: center; justify-content: center;
    cursor: pointer; margin: 28px 0 14px; transition: transform 0.2s;
  }
  .mic-ring:active { transform: scale(0.95); }
  .mic-inner {
    width: 100%; height: 100%; border-radius: 50%;
    background: radial-gradient(circle at 30% 30%, #24193d, #0b0714);
    display: flex; align-items: center; justify-content: center; font-size: 50px;
  }
  .tap-label { font-size: 17px; font-weight: 600; color: #fff; margin-bottom: 18px; letter-spacing: 0.5px; }

  .home-input { width: 100%; display: flex; align-items: center; background: var(--card); border: 1px solid var(--card-border); border-radius: 28px; padding: 6px 6px 6px 16px; margin-bottom: 18px; box-shadow: 0 6px 20px rgba(0,0,0,0.35); }
  .home-input input { flex: 1; background: transparent; border: none; color: #fff; font-size: 14px; outline: none; padding: 8px 4px; }
  .send-pill { width: 42px; height: 42px; border-radius: 50%; border: none; background: linear-gradient(135deg, var(--neon), #7c3aed); color: #fff; font-size: 17px; cursor: pointer; display: flex; align-items: center; justify-content: center; }

  .quick-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; width: 100%; }
  .q-card { background: var(--card); border: 1px solid var(--card-border); border-radius: 16px; padding: 14px 10px; text-align: center; cursor: pointer; }
  .q-card .q-ico { font-size: 20px; margin-bottom: 6px; }
  .q-card .q-title { font-size: 13px; font-weight: 600; color: #fff; }
  .q-card .q-sub { font-size: 10px; color: var(--muted); margin-top: 3px; line-height: 1.3; }

  /* Chat View */
  #chatBox { flex: 1; display: flex; flex-direction: column; gap: 10px; padding: 8px 0; overflow-y: auto; }
  .msg { max-width: 82%; padding: 10px 14px; border-radius: 16px; font-size: 14px; line-height: 1.45; word-wrap: break-word; }
  .msg.user { align-self: flex-end; background: linear-gradient(135deg, #7c3aed, var(--neon)); color: #fff; border-bottom-right-radius: 4px; }
  .msg.bot { align-self: flex-start; background: var(--card); border: 1px solid var(--card-border); color: #f1f5f9; border-bottom-left-radius: 4px; }
  .chat-bar { display: flex; gap: 8px; padding: 10px 0 6px; align-items: center; }
  .chat-bar input { flex: 1; padding: 12px 16px; border-radius: 24px; background: var(--card); border: 1px solid var(--card-border); color: #fff; font-size: 14px; outline: none; }
  .chat-bar button.mic-sm { width: 42px; height: 42px; border-radius: 50%; border: 1px solid var(--card-border); background: var(--card); color: #fff; font-size: 18px; cursor: pointer; }

  /* History & Settings */
  .section-title { font-size: 11px; letter-spacing: 1.5px; color: var(--muted); text-transform: uppercase; margin: 14px 4px 8px; }
  .set-card { background: var(--card); border: 1px solid var(--card-border); border-radius: 16px; overflow: hidden; margin-bottom: 10px; }
  .set-row { display: flex; align-items: center; justify-content: space-between; padding: 14px 16px; border-bottom: 1px solid rgba(255,255,255,0.05); cursor: pointer; }
  .set-row:last-child { border-bottom: none; }
  .set-row .label { font-size: 14px; font-weight: 500; }
  .set-row .sub { font-size: 11px; color: var(--muted); margin-top: 2px; }
  .badge { font-size: 11px; padding: 4px 10px; border-radius: 12px; background: rgba(34,197,94,0.18); color: #4ade80; border: 1px solid rgba(34,197,94,0.35); }
  .modes-wrap { display: flex; flex-wrap: wrap; gap: 8px; padding: 12px 14px; }
  .mode-chip { padding: 7px 14px; border-radius: 18px; font-size: 12px; background: #0c0818; border: 1px solid var(--card-border); color: var(--muted); cursor: pointer; }
  .mode-chip.active { background: linear-gradient(135deg, #7c3aed, var(--neon2)); color: #fff; border-color: transparent; }

  .hist-item { background: var(--card); border: 1px solid var(--card-border); border-radius: 12px; padding: 10px 14px; margin-bottom: 8px; font-size: 13px; color: #e2e8f0; }
  .hist-item small { display: block; color: var(--muted); font-size: 10px; margin-bottom: 3px; }

  /* Bottom Nav */
  .bottom-nav {
    position: fixed; bottom: 12px; left: 14px; right: 14px; height: 64px;
    background: rgba(20,15,36,0.92); backdrop-filter: blur(12px);
    border: 1px solid var(--card-border); border-radius: 32px;
    display: flex; align-items: center; justify-content: space-around; z-index: 20;
    box-shadow: 0 10px 30px rgba(0,0,0,0.5);
  }
  .nav-item { display: flex; flex-direction: column; align-items: center; gap: 3px; font-size: 10px; color: var(--muted); cursor: pointer; width: 58px; }
  .nav-item .ni { font-size: 18px; }
  .nav-item.active { color: #fbbf24; }
  .orb-btn {
    width: 58px; height: 58px; border-radius: 50%; margin-top: -28px;
    background: radial-gradient(circle at 30% 30%, #e9d5ff, #9333ea 45%, #3b0764 100%);
    border: 3px solid #fbbf24;
    box-shadow: 0 0 22px rgba(168,85,247,0.85);
    cursor: pointer; animation: float 3s ease-in-out infinite;
  }
  @keyframes float { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-4px); } }

  /* Live Listening Overlay */
  #voiceOverlay {
    display: none; position: fixed; inset: 0; z-index: 50;
    background: radial-gradient(circle at center, #112b3c 0%, #090614 65%);
    flex-direction: column; align-items: center; justify-content: space-between;
    padding: 40px 24px 50px;
  }
  #voiceOverlay.open { display: flex; }
  .live-orb {
    width: 190px; height: 190px; border-radius: 50%;
    background: radial-gradient(circle at 35% 30%, #e0f2fe, #38bdf8 30%, #0284c7 65%, #0f172a 100%);
    box-shadow: 0 0 60px rgba(56,189,248,0.65), inset 0 0 30px rgba(255,255,255,0.5);
    animation: pulseOrb 1.8s ease-in-out infinite;
  }
  @keyframes pulseOrb { 0%, 100% { transform: scale(1); filter: brightness(1); } 50% { transform: scale(1.09); filter: brightness(1.2); } }
  .live-status { text-align: center; }
  .live-status h2 { font-size: 24px; font-style: italic; font-weight: 500; color: #fff; }
  .live-status p { font-size: 12px; color: var(--muted); margin-top: 6px; }
  .live-controls { display: flex; gap: 28px; align-items: center; }
  .lc-btn { width: 58px; height: 58px; border-radius: 50%; border: none; background: #1e293b; color: #fff; font-size: 22px; cursor: pointer; display: flex; align-items: center; justify-content: center; }
  .lc-btn.end { width: 68px; height: 68px; background: #ef4444; font-size: 26px; }
</style>
</head>
<body>

<header>
  <button class="top-btn" onclick="switchTab('chat')">≡</button>
  <div class="brand">
    <h1>ARYA AI</h1>
    <span>YOUR AI ASSISTANT</span>
  </div>
  <button class="top-btn" onclick="switchTab('settings')">⚙</button>
</header>

<!-- HOME -->
<div id="view-home" class="view active">
  <div class="hero">
    <div class="hero-greet">Hi, I'm Arya ♡</div>
    <div class="hero-badge">Always Here<br>For You ♡</div>
    <div class="mic-ring" onclick="openVoice()">
      <div class="mic-inner">🎙️</div>
    </div>
    <div class="tap-label">Tap to Talk</div>
  </div>

  <div class="home-input">
    <input id="homeInp" type="text" placeholder="Ask me anything...">
    <button class="send-pill" onclick="sendFromHome()">➤</button>
  </div>

  <div class="quick-grid">
    <div class="q-card" onclick="switchTab('chat')">
      <div class="q-ico">💬</div>
      <div class="q-title">Chat</div>
      <div class="q-sub">Get instant answers</div>
    </div>
    <div class="q-card" onclick="quickPrompt('Mera ek shandaar AI image prompt likho')">
      <div class="q-ico">🖼️</div>
      <div class="q-title">Prompt</div>
      <div class="q-sub">Create image ideas</div>
    </div>
    <div class="q-card" onclick="quickPrompt('Mujhe ek chhota motivation quote sunao')">
      <div class="q-ico">✍️</div>
      <div class="q-title">Write</div>
      <div class="q-sub">Notes, code, content</div>
    </div>
  </div>
</div>

<!-- CHAT -->
<div id="view-chat" class="view">
  <div id="chatBox">
    <div class="msg bot">Namaste Rajababu! Main Arya hoon. Bataiye, kya madad karoon?</div>
  </div>
  <form class="chat-bar" id="chatForm">
    <button type="button" class="mic-sm" onclick="openVoice()">🎙️</button>
    <input id="chatInp" type="text" placeholder="Message likhein..." autocomplete="off">
    <button type="submit" class="send-pill" id="chatSend">➤</button>
  </form>
</div>

<!-- HISTORY -->
<div id="view-history" class="view">
  <div class="section-title">Recent Chats</div>
  <div id="histList">
    <div class="hist-item"><small>System</small>Abhi koi nayi chat save nahi hai.</div>
  </div>
</div>

<!-- SETTINGS -->
<div id="view-settings" class="view">
  <div class="section-title">Personality Mode</div>
  <div class="set-card">
    <div class="modes-wrap">
      <div class="mode-chip active" data-mode="normal">Normal</div>
      <div class="mode-chip" data-mode="funny">Funny</div>
      <div class="mode-chip" data-mode="serious">Serious</div>
      <div class="mode-chip" data-mode="girlfriend">Girlfriend</div>
      <div class="mode-chip" data-mode="gutter">Gutter</div>
    </div>
  </div>

  <div class="section-title">AI Settings</div>
  <div class="set-card">
    <div class="set-row" onclick="toggleVoice()">
      <div>
        <div class="label">Voice Reply (TTS)</div>
        <div class="sub" id="voiceSub">Hindi (hi-IN) · Active</div>
      </div>
      <span class="badge" id="voiceBadge">ON</span>
    </div>
    <div class="set-row" onclick="clearLocalHistory()">
      <div>
        <div class="label">Clear Chat History</div>
        <div class="sub">Phone par saved messages hatayein</div>
      </div>
      <span>›</span>
    </div>
    <div class="set-row">
      <div>
        <div class="label">Backend Status</div>
        <div class="sub">Render Cloud · Arya PRO</div>
      </div>
      <span class="badge">Ready</span>
    </div>
  </div>
</div>

<!-- BOTTOM NAV -->
<div class="bottom-nav">
  <div class="nav-item active" data-tab="home" onclick="switchTab('home')"><span class="ni">🏠</span>Home</div>
  <div class="nav-item" data-tab="chat" onclick="switchTab('chat')"><span class="ni">💬</span>Chat</div>
  <div class="orb-btn" onclick="openVoice()"></div>
  <div class="nav-item" data-tab="history" onclick="switchTab('history')"><span class="ni">🕘</span>History</div>
  <div class="nav-item" data-tab="settings" onclick="switchTab('settings')"><span class="ni">⚙</span>Settings</div>
</div>

<!-- LIVE VOICE OVERLAY -->
<div id="voiceOverlay">
  <div style="width:100%;display:flex;justify-content:space-between;align-items:center;">
    <span style="font-size:22px;font-style:italic;font-weight:600;">Arya</span>
    <button class="top-btn" onclick="closeVoice()">⌄</button>
  </div>
  <div class="live-orb"></div>
  <div class="live-status">
    <h2 id="liveStatusText">Arya is listening...</h2>
    <p id="liveSubText">Boliye, main sun rahi hoon</p>
  </div>
  <div class="live-controls">
    <button class="lc-btn" onclick="toggleVoice()">🔇</button>
    <button class="lc-btn end" onclick="closeVoice()">✕</button>
    <button class="lc-btn" onclick="closeVoice()">⌄</button>
  </div>
</div>

<script>
  const chatBox = document.getElementById('chatBox');
  const chatForm = document.getElementById('chatForm');
  const chatInp = document.getElementById('chatInp');
  const homeInp = document.getElementById('homeInp');
  const histList = document.getElementById('histList');
  const voiceOverlay = document.getElementById('voiceOverlay');
  const liveStatusText = document.getElementById('liveStatusText');
  const liveSubText = document.getElementById('liveSubText');

  let voiceEnabled = true;
  let localHistory = JSON.parse(localStorage.getItem('arya_hist') || '[]');
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec = null;

  function switchTab(tab) {
    document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
    document.getElementById('view-' + tab).classList.add('active');
    document.querySelectorAll('.nav-item').forEach(n => n.classList.toggle('active', n.dataset.tab === tab));
    if (tab === 'history') renderHistory();
  }

  function addMsg(text, cls) {
    const d = document.createElement('div');
    d.className = 'msg ' + cls;
    d.textContent = text;
    chatBox.appendChild(d);
    chatBox.scrollTop = chatBox.scrollHeight;
    localHistory.push({ role: cls === 'user' ? 'Rajababu' : 'Arya', text });
    if (localHistory.length > 40) localHistory = localHistory.slice(-40);
    localStorage.setItem('arya_hist', JSON.stringify(localHistory));
  }

  function renderHistory() {
    if (!localHistory.length) {
      histList.innerHTML = '<div class="hist-item"><small>System</small>Abhi koi nayi chat save nahi hai.</div>';
      return;
    }
    histList.innerHTML = localHistory.slice().reverse().map(h =>
      `<div class="hist-item"><small>${h.role}</small>${h.text}</div>`
    ).join('');
  }

  function clearLocalHistory() {
    localHistory = [];
    localStorage.removeItem('arya_hist');
    renderHistory();
  }

  function speakText(text) {
    if (!voiceEnabled || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'hi-IN';
    u.rate = 1.0;
    window.speechSynthesis.speak(u);
  }

  function toggleVoice() {
    voiceEnabled = !voiceEnabled;
    document.getElementById('voiceBadge').textContent = voiceEnabled ? 'ON' : 'OFF';
    document.getElementById('voiceSub').textContent = voiceEnabled ? 'Hindi (hi-IN) · Active' : 'Muted';
    if (!voiceEnabled && 'speechSynthesis' in window) window.speechSynthesis.cancel();
  }

  document.querySelectorAll('.mode-chip').forEach(c => {
    c.addEventListener('click', () => {
      document.querySelectorAll('.mode-chip').forEach(x => x.classList.remove('active'));
      c.classList.add('active');
      sendMessage(c.dataset.mode + ' mode on karo');
    });
  });

  function sendFromHome() {
    const q = homeInp.value.trim();
    if (!q) return;
    homeInp.value = '';
    switchTab('chat');
    sendMessage(q);
  }

  function quickPrompt(q) {
    switchTab('chat');
    sendMessage(q);
  }

  homeInp.addEventListener('keydown', e => { if (e.key === 'Enter') sendFromHome(); });

  async function sendMessage(q) {
    if (!q) return;
    addMsg(q, 'user');
    chatInp.value = '';
    try {
      const res = await fetch('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: q })
      });
      const data = await res.json();
      const reply = data.reply || 'Koi jawab nahi mila.';
      addMsg(reply, 'bot');
      speakText(reply);
      if (voiceOverlay.classList.contains('open')) {
        liveStatusText.textContent = 'Arya';
        liveSubText.textContent = reply;
      }
    } catch (err) {
      addMsg('Connection error: server se sampark nahi ho paya.', 'bot');
    }
  }

  chatForm.addEventListener('submit', e => {
    e.preventDefault();
    sendMessage(chatInp.value.trim());
  });

  function openVoice() {
    voiceOverlay.classList.add('open');
    liveStatusText.textContent = 'Arya is listening...';
    liveSubText.textContent = 'Boliye, main sun rahi hoon';
    if (!SpeechRec) {
      liveStatusText.textContent = 'Mic unsupported';
      liveSubText.textContent = 'Chrome browser use karein';
      return;
    }
    rec = new SpeechRec();
    rec.lang = 'hi-IN';
    rec.interimResults = false;
    rec.onresult = (e) => {
      const txt = e.results[0][0].transcript;
      liveStatusText.textContent = 'Soch rahi hoon...';
      liveSubText.textContent = txt;
      sendMessage(txt);
    };
    rec.onerror = () => { liveStatusText.textContent = 'Sunai nahi diya'; liveSubText.textContent = 'Dobara try karein'; };
    rec.start();
  }

  function closeVoice() {
    voiceOverlay.classList.remove('open');
    if (rec) { try { rec.stop(); } catch(e){} }
  }
</script>
</body>
</html>"""

def _arya_web_reply(msg):
    global current_mode
    low = msg.lower().strip()
    if "normal mode" in low:
        current_mode = "normal"
        return "Normal mode on ho gaya!"
    elif "funny mode" in low:
        current_mode = "funny"
        return "Funny mode on ho gaya! Ab hasne ke liye taiyar ho jao."
    elif "serious mode" in low:
        current_mode = "serious"
        return "Serious mode on hai. Bataiye kya kaam hai."
    elif "girlfriend mode" in low:
        current_mode = "girlfriend"
        return "Girlfriend mode on ho gaya jaan! Bolo kya baat hai?"
    try:
        captured = []
        orig_speak = globals().get("speak")
        def _cap_speak(text):
            captured.append(str(text))
        globals()["speak"] = _cap_speak
        try:
            res = ask_gemini(msg)
        finally:
            if orig_speak:
                globals()["speak"] = orig_speak
        if res:
            return str(res)
        if captured:
            return " ".join(captured)
        return "Jawab nahi mila, ek baar phir se koshish karein."
    except Exception as e:
        return f"Error: {e}"

def app(environ, start_response):
    path = environ.get('PATH_INFO', '/')
    method = environ.get('REQUEST_METHOD', 'GET')

    if path == '/chat' and method == 'POST':
        try:
            length = int(environ.get('CONTENT_LENGTH', 0) or 0)
            raw = environ['wsgi.input'].read(length) if length else b'{}'
            data = _json.loads(raw.decode('utf-8') or '{}')
            reply = _arya_web_reply(data.get('message', ''))
            body = _json.dumps({'reply': reply}).encode('utf-8')
            start_response('200 OK', [('Content-Type', 'application/json')])
            return [body]
        except Exception as e:
            body = _json.dumps({'reply': f'Server error: {e}'}).encode('utf-8')
            start_response('500 Internal Server Error', [('Content-Type', 'application/json')])
            return [body]

    if path == '/manifest.json':
        manifest = {
            "name": "Arya AI Assistant",
            "short_name": "Arya AI",
            "start_url": "/",
            "display": "standalone",
            "background_color": "#0b1220",
            "theme_color": "#0b1220",
            "icons": [
                {
                    "src": "https://cdn-icons-png.flaticon.com/512/4712/4712035.png",
                    "sizes": "512x512",
                    "type": "image/png"
                }
            ]
        }
        body = _json.dumps(manifest).encode('utf-8')
        start_response('200 OK', [('Content-Type', 'application/manifest+json')])
        return [body]

    if path == '/sw.js':
        sw = "self.addEventListener('fetch', function(e) {});"
        start_response('200 OK', [('Content-Type', 'application/javascript')])
        return [sw.encode('utf-8')]

    start_response('200 OK', [('Content-Type', 'text/html; charset=utf-8')])
    return [HTML_UI.encode('utf-8')]




