# tools.py

import json
import os
from datetime import datetime, timedelta
from models import DrinkEntry, MealEntry, DailyData, Settings
from win10toast import ToastNotifier

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "data.json")


# -------------------------------------------------------
# JSON Read and Write Operations
# -------------------------------------------------------

def read_json() -> dict:
    """Reads the data file and returns it as a dictionary."""
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(data: dict) -> None:
    """Saves the dictionary back to the data file."""
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# -------------------------------------------------------
# Object Construction from JSON
# -------------------------------------------------------

def load_settings() -> Settings:
    """Loads current settings from JSON and returns a Settings object."""
    data = read_json()
    current_id = data["settings_current_id"]

    # Finds the active settings record by ID
    current = next(
        s for s in data["settings_history"]
        if s["id"] == current_id
    )

    return Settings(
        daily_goal_ml=current["daily_goal_ml"],
        check_interval_minutes=current["check_interval_minutes"],
        active_start=current["active_hours"]["start"],
        active_end=current["active_hours"]["end"],
        no_drink_before_meal_minutes=current["rules"]["no_drink_before_meal_minutes"],
        no_drink_after_meal_minutes=current["rules"]["no_drink_after_meal_minutes"],
        valid_from=current["valid_from"],
        valid_until=current["valid_until"],
        settings_id=current["id"],
        another_rule=current.get("another_rule", None)
    )


def load_daily_data() -> DailyData:
    """Loads today's data from JSON and returns a DailyData object."""
    data = read_json()
    today = data["today"]

    drinks = [
        DrinkEntry(d["time"], d["amount_ml"])
        for d in today["drinks"]
    ]

    meals = [
        MealEntry(m["time"], m["duration_minutes"])
        for m in data["meals_today"]
    ]

    return DailyData(
        date=today["date"],
        drinks=drinks,
        total_ml=today["total_ml"],
        meals=meals
    )


# -------------------------------------------------------
# Daily Data Actions
# -------------------------------------------------------

def log_drink(amount_ml: int) -> None:
    """Logs a drink and updates the total in the JSON file."""
    roll_over_if_new_day()
    data = read_json()
    drink = DrinkEntry(datetime.now().strftime("%H:%M"), amount_ml)
    data["today"]["drinks"].append(drink.to_dict())
    data["today"]["total_ml"] += amount_ml
    write_json(data)


def add_meal(time: str, duration_minutes: int) -> None:
    """Adds a meal to today's meal list."""
    roll_over_if_new_day()
    data = read_json()
    meal = MealEntry(time, duration_minutes)
    data["meals_today"].append(meal.to_dict())
    write_json(data)

def validate_meal_input(time_text: str, duration_text: str) -> tuple:
    """
    Validates meal input from the GUI.
    Empty time = now. Returns (time_str, duration_minutes, error_message).
    error_message is None when the input is valid.
    """
    time_text = time_text.strip()
    duration_text = duration_text.strip()

    # Time: empty means "now", otherwise must be HH:MM
    if not time_text:
        start = datetime.strptime(datetime.now().strftime("%H:%M"), "%H:%M")
    else:
        try:
            start = datetime.strptime(time_text, "%H:%M")
        except ValueError:
            return None, None, "שעה לא תקינה — יש להזין בפורמט HH:MM (למשל 13:30)"

    # Duration: whole number between 1 and 180 minutes
    if not duration_text.isdigit() or not (1 <= int(duration_text) <= 180):
        return None, None, "משך הארוחה חייב להיות מספר בין 1 ל-180 דקות"
    duration = int(duration_text)
    end = start + timedelta(minutes=duration)

    # A meal cannot run past midnight (it would belong to two different days)
    if end.date() != start.date():
        return None, None, "הארוחה לא יכולה להימשך אחרי חצות"

    # No overlap with meals already logged today
    for meal in load_daily_data().get_meals():
        if start < meal.get_end_as_datetime() and meal.get_start_as_datetime() < end:
            return None, None, f"חופף לארוחה קיימת ({meal.get_time()}–{meal.get_end_time_str()})"

    return start.strftime("%H:%M"), duration, None

def get_today_str() -> str:
    """Returns today's date as YYYY-MM-DD."""
    return datetime.now().strftime("%Y-%m-%d")


def roll_over_if_new_day() -> bool:
    """
    Checks whether the stored 'today' belongs to a previous date.
    If so: archives it into history (once) and opens a clean, empty day.
    Returns True if a rollover happened.
    Safe to call as often as needed (agent run, GUI refresh, before writes).
    """
    data = read_json()
    stored_date = data["today"]["date"]

    if stored_date == get_today_str():
        return False

    # Use the goal that was valid on the archived day (fallback: current goal)
    goal = None
    for record in sorted(data["settings_history"], key=lambda r: r["valid_from"]):
        if record["valid_from"] <= stored_date:
            goal = record["daily_goal_ml"]
    if goal is None:
        goal = load_settings().get_daily_goal_ml()

    # Never create a duplicate history entry for the same date
    if not any(entry["date"] == stored_date for entry in data["history"]):
        data["history"].append({
            "date": stored_date,
            "total_ml": data["today"]["total_ml"],
            "goal_met": data["today"]["total_ml"] >= goal
        })

    # Open a new empty day
    data["today"] = {
        "date": get_today_str(),
        "drinks": [],
        "total_ml": 0
    }
    data["meals_today"] = []
    write_json(data)
    return True


# -------------------------------------------------------
# Settings Actions
# -------------------------------------------------------

def save_settings(new_settings: Settings, old_settings: Settings) -> None:
    """
    Saves settings to JSON.
    If values are identical -> extends valid_until by 30 days.
    If values changed -> adds a new settings record.
    """
    data = read_json()

    if new_settings.equals_values(old_settings):
        # Settings are identical — extends the existing record
        old_settings.extend_by_one_month()
        for s in data["settings_history"]:
            if s["id"] == old_settings.get_settings_id():
                s["valid_until"] = old_settings.get_valid_until()
                break
    else:
        # Settings are different — adds a new record
        new_id = data["settings_current_id"] + 1
        new_settings_dict = new_settings.to_dict()
        new_settings_dict["id"] = new_id
        data["settings_history"].append(new_settings_dict)
        data["settings_current_id"] = new_id

    write_json(data)


# -------------------------------------------------------
# Drinking Logic Validation
# -------------------------------------------------------

def is_ok_to_drink() -> bool:
    """
    Checks meal rules from settings.
    Returns True if it's OK to drink right now.
    """
    settings = load_settings()
    daily_data = load_daily_data()
    now = datetime.now()

    before_minutes = settings.get_no_drink_before_meal_minutes()
    after_minutes = settings.get_no_drink_after_meal_minutes()

    for meal in daily_data.get_meals():
        meal_start = meal.get_start_as_datetime().replace(
            year=now.year, month=now.month, day=now.day
        )
        meal_end = meal.get_end_as_datetime().replace(
            year=now.year, month=now.month, day=now.day
        )

        no_drink_start = meal_start - timedelta(minutes=before_minutes)
        no_drink_end = meal_end + timedelta(minutes=after_minutes)

        if no_drink_start <= now <= no_drink_end:
            return False

    return True


def get_status() -> dict:
    """Returns a full status summary for the Agent / Gemini."""
    settings = load_settings()
    daily_data = load_daily_data()
    now = datetime.now()

    last_drink = daily_data.get_last_drink_time()
    minutes_since_last = (
        int((now - last_drink.replace(year=now.year,
                                      month=now.month, day=now.day)).total_seconds() / 60)
        if last_drink else None
    )

    return {
        "current_time": now.strftime("%H:%M"),
        "total_ml_today": daily_data.get_total_ml(),
        "daily_goal_ml": settings.get_daily_goal_ml(),
        "progress_percent": daily_data.get_progress_percent(settings.get_daily_goal_ml()),
        "drinks_count": daily_data.get_drinks_count(),
        "minutes_since_last_drink": minutes_since_last,
        "ok_to_drink": is_ok_to_drink(),
        "is_active_hour": settings.is_active_hour(),
        "settings_expired": settings.is_expired()
    }

# הוסף ל-tools.py

def get_history_page(view: str, offset: int) -> dict:
    """
    Returns a page of history data.
    view: 'day' | 'week' | 'month'
    offset: 0 = current period, 1 = one period back, etc.
    Negative offset (into the future) is blocked — returns offset=0 instead.
    """
    if offset < 0:
        offset = 0  # לא ניתן לדפדף לעתיד

    data = read_json()
    settings = load_settings()
    goal = settings.get_daily_goal_ml()

    # Index every stored day by its date: history + the current day
    days_by_date = {entry["date"]: entry for entry in data["history"]}
    days_by_date[data["today"]["date"]] = {
        "date": data["today"]["date"],
        "total_ml": data["today"]["total_ml"],
        "goal_met": data["today"]["total_ml"] >= goal
    }

    if view == "day":
        page_size = 3
    elif view == "week":
        page_size = 7
    else:  # month
        page_size = 30

    # The page is built from real calendar dates, counted back from today,
    # so days on which the app was closed still get their own place
    today = datetime.strptime(get_today_str(), "%Y-%m-%d")
    newest = today - timedelta(days=offset * page_size)

    page = []
    for i in range(page_size):  # newest to oldest
        date_str = (newest - timedelta(days=i)).strftime("%Y-%m-%d")
        if date_str in days_by_date:
            page.append(days_by_date[date_str])
        else:
            # Nothing was recorded on this day (the app was not used)
            page.append({"date": date_str, "total_ml": 0,
                         "goal_met": False, "no_data": True})

    oldest_on_page = (newest - timedelta(days=page_size - 1)).strftime("%Y-%m-%d")
    has_older = any(date < oldest_on_page for date in days_by_date)  # older data exists
    has_newer = offset > 0  # can go forward, but never past today

    return {
        "days": page,
        "has_older": has_older,
        "has_newer": has_newer,
        "offset": offset
    }


# -------------------------------------------------------
# Windows Desktop Notifications
# -------------------------------------------------------

def send_notification(title: str, message: str) -> None:
    """Sends a Windows desktop notification (never crashes the caller)."""
    try:
        ToastNotifier().show_toast(title, message, duration=6, threaded=True)
    except Exception as e:
        print(f"שגיאת התראה: {e}")

def notify_settings_renewal() -> None:
    """Sends a notification asking the user to review their settings."""
    send_notification(
        "⚙️ DrinkAgent — עדכון הגדרות",
        "חלף חודש! פתח את האפליקציה כדי לעדכן או לאשר את ההגדרות."
    )
