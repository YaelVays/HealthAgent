# agent.py

import json
import os
import requests
import time
import truststore
import urllib3.util.connection as urllib3_connection

from datetime import datetime
from dotenv import load_dotenv
from tools import (
    load_settings,
    roll_over_if_new_day,
    get_status,
    is_ok_to_drink,
    send_notification,
    notify_settings_renewal
)

# Use the Windows certificate store (fixes SSL errors caused by antivirus/proxy HTTPS inspection)
truststore.inject_into_ssl()

# Connect over IPv4 only. On this network IPv6 is not routed: every IPv6 address
# of Google hangs until the timeout, and with 8 of them a check took ~160 seconds.
urllib3_connection.HAS_IPV6 = False

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models/"
# First model is the main one, the rest are fallbacks when Google answers 503 (overloaded)
GEMINI_MODELS = ["gemini-flash-lite-latest", "gemini-flash-latest"]
# (connect, read) in seconds: connecting is fast or not at all,
# but the fallback model may think for ~25 seconds before it answers
REQUEST_TIMEOUT = (5, 60)

SYSTEM_PROMPT = """
You are a smart hydration tracking agent.
Your job is to decide whether to remind the user to drink water right now.

Rules (already checked externally — trust the data):
- ok_to_drink: false means we are too close to a meal — do NOT notify
- is_active_hour: false means the user is outside active hours — do NOT notify
- Be encouraging but not annoying
- Do not remind again if the user drank recently (about 40 minutes or less)
- Write both "message" and "reason" in Hebrew
- Keep the message short and friendly, and vary the wording

Given the current status, decide:
1. Should we notify? (true/false)
2. What message to send?
3. Why did you decide this?

Respond ONLY in valid JSON, no extra text:
{
  "should_notify": true,
  "message": "הגיע הזמן לשתות כוס מים! 💧",
  "reason": "עברו 90 דקות מהשתייה האחרונה והיעד עוד לא הושג"
}
"""


# -------------------------------------------------------
# Gemini API call
# -------------------------------------------------------

def _call_model(model: str, body: dict, headers: dict, max_retries: int = 2) -> dict:
    """Calls one Gemini model. Retries a 503 (overload) a few times before giving up."""
    url = f"{GEMINI_BASE_URL}{model}:generateContent"

    for attempt in range(1, max_retries + 1):
        response = requests.post(url, json=body, headers=headers, timeout=REQUEST_TIMEOUT)

        if response.status_code == 503 and attempt < max_retries:
            wait = attempt * 3  # 3 seconds, then 6, ...
            print(f"{model}: השרת עמוס (503) — ניסיון {attempt}/{max_retries}, ממתין {wait}ש'")
            time.sleep(wait)
            continue

        response.raise_for_status()  # a 503 on the last attempt raises here
        raw = response.json()
        text = raw["candidates"][0]["content"]["parts"][0]["text"]
        text = text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(text)


def ask_gemini(status: dict) -> dict:
    """Sends the current status to Gemini and returns its decision.
    If the main model is overloaded (503) or times out, tries the fallback model."""

    if not GEMINI_API_KEY:
        raise RuntimeError("חסר GEMINI_API_KEY בקובץ .env")

    prompt = f"{SYSTEM_PROMPT}\n\nCurrent status:\n{json.dumps(status, ensure_ascii=False)}"
    body = {"contents": [{"parts": [{"text": prompt}]}]}
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": GEMINI_API_KEY.strip()
    }

    last_error = None
    for model in GEMINI_MODELS:
        try:
            return _call_model(model, body, headers)
        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 503:
                last_error = e
                print(f"{model} עמוס — מנסה מודל גיבוי")
                continue
            raise  # any other HTTP error (401, 404...) - fallback will not help
        except requests.exceptions.Timeout as e:
            last_error = e
            print(f"{model}: תם הזמן — מנסה מודל גיבוי")
            continue

    raise last_error


# -------------------------------------------------------
# One agent check (used by the GUI timer and by Task Scheduler)
# -------------------------------------------------------

def _result(notified: bool, message: str | None, summary: str) -> dict:
    """Prints the summary and returns it in a structure the GUI can display."""
    print(summary)
    return {"notified": notified, "message": message, "summary": summary}


def run_agent() -> dict:
    """
    Runs a single check: local rules first (no API cost), then Gemini decides.
    Returns {"notified": bool, "message": str | None, "summary": str}.
    """
    stamp = datetime.now().strftime("%H:%M")

    # New date -> archive the old day into history and open an empty one
    if roll_over_if_new_day():
        print(f"[{stamp}] יום חדש — הנתונים הקודמים הועברו להיסטוריה")

    settings = load_settings()

    if not settings.is_active_hour():
        return _result(False, None, f"[{stamp}] מחוץ לשעות פעילות — לא פועל")

    if settings.is_expired():
        notify_settings_renewal()
        return _result(False, None, f"[{stamp}] הגדרות פגו — נשלחה התראה לעדכון")

    if not is_ok_to_drink():
        return _result(False, None, f"[{stamp}] קרוב לארוחה — לא מתריע")

    status = get_status()

    if status["progress_percent"] >= 100:
        return _result(False, None, f"[{stamp}] יעד היום הושג! 🎉")

    print(f"[{stamp}] שואל את Gemini...")
    try:
        decision = ask_gemini(status)
    except Exception as e:
        return _result(False, None, f"[{stamp}] שגיאת Gemini: {e}")

    if decision["should_notify"]:
        send_notification("💧 DrinkAgent", decision["message"])
        return _result(True, decision["message"],
                       f"[{stamp}] התראה נשלחה: {decision['message']} | סיבה: {decision['reason']}")

    return _result(False, None, f"[{stamp}] אין צורך בתזכורת: {decision['reason']}")


# -------------------------------------------------------
# Entry point (manual run / Windows Task Scheduler)
# -------------------------------------------------------

if __name__ == "__main__":
    run_agent()