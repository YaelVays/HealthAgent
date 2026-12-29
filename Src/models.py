from datetime import datetime, timedelta


class DrinkEntry:
    """Represents a single drink entry."""

    def __init__(self, time: str, amount_ml: int):
        self.__time = time
        self.__amount_ml = amount_ml

    # --- Getters ---
    def get_time(self) -> str:
        return self.__time

    def get_amount_ml(self) -> int:
        return self.__amount_ml

    # --- Utility Methods ---
    def get_time_as_datetime(self) -> datetime:
        """Returns the time as a datetime object for calculations."""
        return datetime.strptime(self.__time, "%H:%M")

    def is_large_drink(self) -> bool:
        """Checks if the drink is large (above 400ml)."""
        return self.__amount_ml >= 400

    def is_small_drink(self) -> bool:
        """Checks if the drink is small (less than 100ml)."""
        return self.__amount_ml < 100

    def to_dict(self) -> dict:
        """Converts the entry to a dictionary for JSON storage."""
        return {
            "time": self.__time,
            "amount_ml": self.__amount_ml
        }

    def __str__(self) -> str:
        return f"🥤 {self.__time} — {self.__amount_ml}מ״ל"


# -------------------------------------------------------

class MealEntry:
    """Represents a single meal entry."""

    def __init__(self, time: str, duration_minutes: int):
        self.__time = time
        self.__duration_minutes = duration_minutes

    # --- Getters ---
    def get_time(self) -> str:
        return self.__time

    def get_duration_minutes(self) -> int:
        return self.__duration_minutes

    # --- Utility Methods ---
    def get_start_as_datetime(self) -> datetime:
        """Returns the meal start time as a datetime object."""
        return datetime.strptime(self.__time, "%H:%M")

    def get_end_as_datetime(self) -> datetime:
        """Returns the meal end time as a datetime object."""
        start = self.get_start_as_datetime()
        return start + timedelta(minutes=self.__duration_minutes)

    def get_end_time_str(self) -> str:
        """Returns the meal end time as a string."""
        return self.get_end_as_datetime().strftime("%H:%M")

    def to_dict(self) -> dict:
        return {
            "time": self.__time,
            "duration_minutes": self.__duration_minutes
        }

    def __str__(self) -> str:
        return f"🍽️ ארוחה בשעה {self.__time} (משך: {self.__duration_minutes} דק')"


# -------------------------------------------------------

class Settings:
    """Represents the user settings with monthly validity tracking."""

    def __init__(self, daily_goal_ml: int, check_interval_minutes: int,
                 active_start: str, active_end: str,
                 no_drink_before_meal_minutes: int,
                 no_drink_after_meal_minutes: int,
                 another_rule: str = None,
                 valid_from: str = None,
                 valid_until: str = None,
                 settings_id: int = 1):
        self.__daily_goal_ml = daily_goal_ml
        self.__check_interval_minutes = check_interval_minutes
        self.__active_start = active_start
        self.__active_end = active_end
        self.__no_drink_before_meal_minutes = no_drink_before_meal_minutes
        self.__no_drink_after_meal_minutes = no_drink_after_meal_minutes
        self.__settings_id = settings_id

        # start another Rule
        self.__another_rule = another_rule or None

        # start date - today if didn't get
        self.__valid_from = valid_from or datetime.now().strftime("%Y-%m-%d")

        # end date - 30 days from the start date
        if valid_until:
            self.__valid_until = valid_until
        else:
            self.__valid_until = (
                    datetime.now() + timedelta(days=30)
            ).strftime("%Y-%m-%d")

    # --- Getters ---
    def get_daily_goal_ml(self) -> int:
        return self.__daily_goal_ml

    def get_check_interval_minutes(self) -> int:
        return self.__check_interval_minutes

    def get_active_start(self) -> str:
        return self.__active_start

    def get_active_end(self) -> str:
        return self.__active_end

    def get_no_drink_before_meal_minutes(self) -> int:
        return self.__no_drink_before_meal_minutes

    def get_no_drink_after_meal_minutes(self) -> int:
        return self.__no_drink_after_meal_minutes

    def get_another_rule(self) -> str:
        if self.__another_rule is None:
            raise ValueError("שגיאה! אין כלל נוסף")
        return self.__another_rule

    def get_valid_from(self) -> str:
        return self.__valid_from

    def get_valid_until(self) -> str:
        return self.__valid_until

    def get_settings_id(self) -> int:
        return self.__settings_id

    # --- Setters ---
    def set_daily_goal_ml(self, value: int) -> None:
        if value <= 0:
            raise ValueError("יעד שתייה חייב להיות חיובי")
        self.__daily_goal_ml = value

    def set_check_interval_minutes(self, value: int) -> None:
        if value < 5:
            raise ValueError("מינימום בדיקה כל 5 דקות")
        self.__check_interval_minutes = value

    def set_another_rule(self, value: str) -> None:
        self.__another_rule = value

    # --- Utility Methods ---
    def is_active_hour(self) -> bool:
        """Checks if the current time is within active hours."""
        now = datetime.now().strftime("%H:%M")
        return self.__active_start <= now <= self.__active_end

    def is_expired(self) -> bool:
        """Checks if the current settings have passed their valid_until date."""
        today = datetime.now().strftime("%Y-%m-%d")
        return today >= self.__valid_until

    def extend_by_one_month(self) -> None:
        """Extends valid_until by 30 days (settings unchanged).
        Counts from today if the settings already expired, so an approval
        made long after the expiry still gives a full month."""
        current_until = datetime.strptime(self.__valid_until, "%Y-%m-%d")
        today = datetime.strptime(datetime.now().strftime("%Y-%m-%d"), "%Y-%m-%d")
        start = max(current_until, today)
        self.__valid_until = (start + timedelta(days=30)).strftime("%Y-%m-%d")

    def equals_values(self, other: "Settings") -> bool:
        """Checks if two Settings objects have identical values (ignoring dates/id)."""
        return (
                self.__daily_goal_ml == other.get_daily_goal_ml() and
                self.__check_interval_minutes == other.get_check_interval_minutes() and
                self.__active_start == other.get_active_start() and
                self.__active_end == other.get_active_end() and
                self.__no_drink_before_meal_minutes == other.get_no_drink_before_meal_minutes() and
                self.__no_drink_after_meal_minutes == other.get_no_drink_after_meal_minutes() and
                self.__another_rule == other.__another_rule
        )

    def to_dict(self) -> dict:
        return {
            "id": self.__settings_id,
            "valid_from": self.__valid_from,
            "valid_until": self.__valid_until,
            "daily_goal_ml": self.__daily_goal_ml,
            "check_interval_minutes": self.__check_interval_minutes,
            "active_hours": {
                "start": self.__active_start,
                "end": self.__active_end
            },
            "rules": {
                "no_drink_before_meal_minutes": self.__no_drink_before_meal_minutes,
                "no_drink_after_meal_minutes": self.__no_drink_after_meal_minutes
            },
            "another_rule": self.__another_rule
        }

    def __str__(self) -> str:
        return (f"⚙️ הגדרות #{self.__settings_id}: יעד {self.__daily_goal_ml}מ״ל | "
                f"בדיקה כל {self.__check_interval_minutes} דק' | "
                f"פעיל {self.__active_start}–{self.__active_end} | "
                f"בתוקף עד {self.__valid_until}")


# -------------------------------------------------------

class DailyData:
    """Represents the complete data for a single day."""

    def __init__(self, date: str, drinks: list[DrinkEntry],
                 total_ml: int, meals: list[MealEntry]):
        self.__date = date
        self.__drinks = drinks
        self.__total_ml = total_ml
        self.__meals = meals

    # --- Getters ---
    def get_date(self) -> str:
        return self.__date

    def get_drinks(self) -> list[DrinkEntry]:
        return self.__drinks

    def get_total_ml(self) -> int:
        return self.__total_ml

    def get_meals(self) -> list[MealEntry]:
        return self.__meals

    # --- Utility Methods ---
    def add_drink(self, drink: DrinkEntry) -> None:
        """Adds a drink entry and updates the total amount."""
        self.__drinks.append(drink)
        self.__total_ml += drink.get_amount_ml()

    def add_meal(self, meal: MealEntry) -> None:
        """Adds a meal entry to the day."""
        self.__meals.append(meal)

    def get_progress_percent(self, goal_ml: int) -> float:
        """Calculates the goal achievement percentage."""
        return min(round((self.__total_ml / goal_ml) * 100, 1), 100.0)

    def get_last_drink_time(self) -> datetime | None:
        """Returns the time of the last drink."""
        if not self.__drinks:
            return None
        return self.__drinks[-1].get_time_as_datetime()

    def get_drinks_count(self) -> int:
        """Returns the total number of drinks today."""
        return len(self.__drinks)

    def is_goal_met(self, goal_ml: int) -> bool:
        """Checks if the daily goal has been met."""
        return self.__total_ml >= goal_ml

    def to_dict(self) -> dict:
        return {
            "date": self.__date,
            "drinks": [d.to_dict() for d in self.__drinks],
            "total_ml": self.__total_ml
        }

    def __str__(self) -> str:
        return (f"📅 {self.__date} | "
                f"שתייה: {self.__total_ml}מ״ל | "
                f"מספר שתיות: {self.get_drinks_count()}")
