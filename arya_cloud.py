import os
import json
import urllib.request
import urllib.error
from datetime import datetime, timezone

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
OFFLINE_QUEUE = os.path.expanduser("~/arya_offline_queue.json")
MONTHLY_BUDGET = 5000  # Apna budget yahan badal sakte ho


def _headers():
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }


def _request(endpoint, method="GET", payload=None):
    url = f"{SUPABASE_URL}/rest/v1/{endpoint}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=_headers(), method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        body = resp.read().decode()
        return json.loads(body) if body else None


def detect_category(item_text):
    t = item_text.lower()
    categories = {
        "Food": ["chai", "coffee", "khana", "roti", "nashta", "lunch", "dinner", "snack", "momos", "pizza", "burger", "milk", "doodh"],
        "Travel": ["auto", "bus", "train", "petrol", "diesel", "bike", "cab", "uber", "ola", "fare", "kiraya"],
        "Recharge": ["recharge", "data", "jio", "airtel", "vi", "bill", "wifi", "electricity", "bijli"],
        "Shopping": ["shirt", "kapda", "shoes", "amazon", "flipkart", "phone", "cable", "cover"],
    }
    for cat, words in categories.items():
        if any(w in t for w in words):
            return cat
    return "General"


def _save_offline(record):
    queue = []
    if os.path.exists(OFFLINE_QUEUE):
        try:
            with open(OFFLINE_QUEUE, "r", encoding="utf-8") as f:
                queue = json.load(f)
        except Exception:
            queue = []
    queue.append(record)
    with open(OFFLINE_QUEUE, "w", encoding="utf-8") as f:
        json.dump(queue, f, ensure_ascii=False, indent=2)


def sync_offline_queue():
    if not os.path.exists(OFFLINE_QUEUE):
        return 0
    try:
        with open(OFFLINE_QUEUE, "r", encoding="utf-8") as f:
            queue = json.load(f)
    except Exception:
        return 0

    remaining = []
    synced = 0
    for rec in queue:
        try:
            _request("arya_expenses", method="POST", payload=rec)
            synced += 1
        except Exception:
            remaining.append(rec)

    if remaining:
        with open(OFFLINE_QUEUE, "w", encoding="utf-8") as f:
            json.dump(remaining, f, ensure_ascii=False, indent=2)
    else:
        os.remove(OFFLINE_QUEUE)
    return synced


def add_expense(item, amount):
    sync_offline_queue()
    category = detect_category(item)
    payload = {"item": item, "amount": float(amount), "category": category}
    try:
        _request("arya_expenses", method="POST", payload=payload)
        month_total = get_total("month")
        msg = f"Saved: {item} Rs {amount} ({category})."
        if month_total >= MONTHLY_BUDGET:
            msg += f" Alert: Monthly budget Rs {MONTHLY_BUDGET} cross ho gaya! Total: Rs {month_total}."
        elif month_total >= MONTHLY_BUDGET * 0.8:
            msg += f" Warning: Budget ka 80% se zyada use ho gaya (Total: Rs {month_total})."
        return True, msg
    except Exception as e:
        _save_offline(payload)
        return False, f"Offline saved: {item} Rs {amount} (Net aate hi sync ho jayega)."


def get_total(period="today"):
    now = datetime.now(timezone.utc)
    if period == "today":
        start = now.strftime("%Y-%m-%dT00:00:00Z")
    else:
        start = now.strftime("%Y-%m-01T00:00:00Z")
    rows = _request(f"arya_expenses?select=amount,created_at&created_at=gte.{start}")
    return sum(float(r.get("amount", 0) or 0) for r in (rows or []))


def delete_last_expense():
    rows = _request("arya_expenses?select=id,item,amount&order=created_at.desc&limit=1")
    if not rows:
        return False, "Delete karne ke liye koi expense nahi mila."
    last = rows[0]
    _request(f"arya_expenses?id=eq.{last['id']}", method="DELETE")
    return True, f"Deleted: {last['item']} (Rs {last['amount']})"


def add_note(content):
    try:
        _request("arya_notes", method="POST", payload={"content": content})
        return True, f"Note saved: {content}"
    except Exception as e:
        return False, f"Note save error: {e}"


def get_notes(limit=5):
    rows = _request(f"arya_notes?select=id,content,created_at&order=created_at.desc&limit={limit}")
    return rows or []
