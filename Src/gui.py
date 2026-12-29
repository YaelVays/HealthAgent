# gui.py

import queue
import threading
import customtkinter as ctk
from datetime import datetime
from agent import run_agent
from tools import (
    load_settings,
    load_daily_data,
    get_status,
    log_drink,
    add_meal,
    save_settings,
    get_history_page,
    roll_over_if_new_day,
    validate_meal_input
)
from models import Settings

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

TURQUOISE = "#22d3ee"
TURQUOISE_DARK = "#0e7490"
BG_CARD = "#0891b2"
FIRST_CHECK_DELAY_SECONDS = 10  # first Gemini check after the app opens
HISTORY_COLUMNS = {"day": 3, "week": 7, "month": 6}  # cards per row in each history view


class DrinkAgentApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("DrinkAgent")
        self.geometry("400x780+80+0")  # open at the top of the screen so the bottom is not hidden
        self.configure(fg_color=TURQUOISE_DARK)

        self.history_view = "day"  # day / week / month
        self.history_offset = 0  # 0 = הווה, לא שלילי לעולם

        self.home_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.settings_frame = ctk.CTkFrame(self, fg_color="transparent")

        self.build_home_screen()
        self.build_settings_screen()

        self.show_home()
        self.schedule_new_day_check()

        # Background Gemini checks: the thread puts results here, the window reads them
        self.agent_queue = queue.Queue()
        self.agent_running = False
        self.poll_agent_queue()

        # Automatic mode: first check a few seconds after opening, then every check_interval_minutes
        self.after(FIRST_CHECK_DELAY_SECONDS * 1000, self.scheduled_check)

    # -----------------------------------------------------
    # ניווט בין מסכים
    # -----------------------------------------------------

    def schedule_new_day_check(self) -> None:
        """Checks every minute whether the date changed while the app is open."""
        if roll_over_if_new_day():
            self.history_offset = 0
            self.refresh_home()
        self.after(60_000, self.schedule_new_day_check)

    def show_home(self):
        self.settings_frame.pack_forget()
        self.home_frame.pack(fill="both", expand=True, padx=16, pady=16)
        self.refresh_home()

    def show_settings(self):
        self.home_frame.pack_forget()
        self.settings_frame.pack(fill="both", expand=True, padx=16, pady=16)
        self.load_settings_into_form()

    # -----------------------------------------------------
    # מסך הבית
    # -----------------------------------------------------

    def build_home_screen(self):
        top = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        top.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(top, text="DrinkAgent", font=("Arial", 20, "bold"),
                     text_color="white").pack(side="left")
        ctk.CTkButton(top, text="⚙", width=36, command=self.show_settings,
                      fg_color="#1a6b82").pack(side="right")
        # Runs a Gemini check right now, without waiting for the timer
        ctk.CTkButton(top, text="🔔", width=36, command=self.run_check_now,
                      fg_color="#1a6b82").pack(side="right", padx=(0, 6))
        self.home_top = top

        # Expired-settings banner: built now, shown by refresh_home only when needed
        self.expired_banner = ctk.CTkFrame(self.home_frame, fg_color="#b45309", corner_radius=10)
        self.expired_label = ctk.CTkLabel(self.expired_banner, text="", text_color="white",
                                          font=("Arial", 12, "bold"), wraplength=340)
        self.expired_label.pack(padx=10, pady=(8, 4))
        banner_buttons = ctk.CTkFrame(self.expired_banner, fg_color="transparent")
        banner_buttons.pack(pady=(0, 8))
        ctk.CTkButton(banner_buttons, text="אשר לחודש נוסף", width=130,
                      fg_color="white", text_color="#78350f", hover_color="#fde68a",
                      command=self.on_renew_settings).pack(side="left", padx=4)
        ctk.CTkButton(banner_buttons, text="עדכן הגדרות", width=110,
                      fg_color="#78350f", hover_color="#92400e",
                      command=self.show_settings).pack(side="left", padx=4)

        self.progress_label = ctk.CTkLabel(
            self.home_frame, text="", font=("Arial", 26, "bold"), text_color="white"
        )
        self.progress_label.pack(pady=(10, 0))

        self.progress_bar = ctk.CTkProgressBar(self.home_frame, width=300,
                                               progress_color=TURQUOISE)
        self.progress_bar.pack(pady=10)

        # כפתורי הוספה מהירה
        quick_row = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        quick_row.pack(fill="x", pady=10)
        for amount in (250, 350, 500):
            ctk.CTkButton(
                quick_row, text=f"{amount} מ״ל", width=90,
                fg_color="#1a6b82",
                command=lambda a=amount: self.on_log_drink(a)
            ).pack(side="left", expand=True, padx=4)

        # כמות חופשית
        free_row = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        free_row.pack(fill="x", pady=(0, 16))
        self.custom_amount_entry = ctk.CTkEntry(free_row, placeholder_text="כמות חופשית (מ״ל)")
        self.custom_amount_entry.pack(side="left", expand=True, fill="x", padx=(0, 6))
        ctk.CTkButton(free_row, text="+", width=40, fg_color=TURQUOISE,
                      text_color="#083344",
                      command=self.on_log_custom_drink).pack(side="left")

        # Today's meals
        ctk.CTkLabel(self.home_frame, text="ארוחות היום", text_color="#cffafe",
                     font=("Arial", 13)).pack(anchor="w")
        self.meals_frame = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        self.meals_frame.pack(fill="x", pady=(4, 8))

        # Add-meal row: start time (empty = now), duration, button
        meal_row = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        meal_row.pack(fill="x")
        self.meal_time_entry = ctk.CTkEntry(meal_row, width=110,
                                            placeholder_text="שעה (ריק=עכשיו)")
        self.meal_time_entry.pack(side="left", padx=(0, 6))
        self.meal_duration_entry = ctk.CTkEntry(meal_row, width=70,
                                                placeholder_text="דקות")
        self.meal_duration_entry.insert(0, "30")
        self.meal_duration_entry.pack(side="left", padx=(0, 6))
        ctk.CTkButton(meal_row, text="🍽️ הוסף ארוחה", fg_color=TURQUOISE,
                      text_color="#083344",
                      command=self.on_add_meal).pack(side="left", expand=True, fill="x")

        self.meal_error_label = ctk.CTkLabel(
            self.home_frame, text="", text_color="#fca5a5",
            font=("Arial", 11), wraplength=360, justify="left"
        )
        self.meal_error_label.pack(anchor="w", pady=(2, 12))

        # היסטוריה
        hist_header = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        hist_header.pack(fill="x")
        ctk.CTkLabel(hist_header, text="היסטוריה", text_color="#cffafe",
                     font=("Arial", 13)).pack(side="left")

        toggle_row = ctk.CTkFrame(hist_header, fg_color="transparent")
        toggle_row.pack(side="right")
        self.view_buttons = {}
        for view, label in (("day", "ימים"), ("week", "שבוע"), ("month", "חודש")):
            btn = ctk.CTkButton(
                toggle_row, text=label, width=50, height=24, font=("Arial", 11),
                command=lambda v=view: self.set_history_view(v)
            )
            btn.pack(side="left", padx=2)
            self.view_buttons[view] = btn

        # Navigation row: ◀ older | date range | newer ▶
        nav_row = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        nav_row.pack(fill="x", pady=(6, 4))

        self.btn_older = ctk.CTkButton(nav_row, text="◀", width=32,
                                       command=lambda: self.shift_history(1))
        self.btn_older.pack(side="left")

        self.btn_newer = ctk.CTkButton(nav_row, text="▶", width=32,
                                       command=lambda: self.shift_history(-1))
        self.btn_newer.pack(side="right")

        self.history_range_label = ctk.CTkLabel(
            nav_row, text="", text_color="#a5f3fc", font=("Arial", 12)
        )
        self.history_range_label.pack(side="left", expand=True)

        # Status line of the last Gemini check / reminder.
        # Packed at the bottom BEFORE the history grid, so the grid can never push it out of view
        self.agent_status_label = ctk.CTkLabel(
            self.home_frame, text="הבדיקה הראשונה של Gemini תתבצע בעוד רגע...",
            text_color="#a5f3fc", font=("Arial", 12), wraplength=360, justify="left"
        )
        self.agent_status_label.pack(side="bottom", pady=(8, 0), anchor="w")

        # Grid of day cards - uses all the free space at the bottom of the window
        self.history_row = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        self.history_row.pack(fill="both", expand=True, pady=(4, 0))

        self.update_view_buttons()

    def refresh_home(self):
        roll_over_if_new_day()
        status = get_status()
        daily = load_daily_data()

        self.progress_label.configure(
            text=f"{status['total_ml_today']} / {status['daily_goal_ml']} מ״ל"
        )
        self.progress_bar.set(min(status["progress_percent"] / 100, 1.0))

        # Show the banner only while the settings are expired
        settings = load_settings()
        if settings.is_expired():
            # No date in this text: Tk mixes up Hebrew + numbers, and the date added nothing
            self.expired_label.configure(text="⚠ תוקף ההגדרות פג. עד שתאשרי, לא יישלחו תזכורות")
            self.expired_banner.pack(fill="x", pady=(0, 8), after=self.home_top)
        else:
            self.expired_banner.pack_forget()

        # ניקוי ובנייה מחדש של רשימת ארוחות היום
        for widget in self.meals_frame.winfo_children():
            widget.destroy()

        meals = daily.get_meals()
        if not meals:
            ctk.CTkLabel(self.meals_frame, text="לא נרשמו ארוחות היום",
                         text_color="#a5f3fc", font=("Arial", 12)).pack(anchor="w")
        else:
            for meal in sorted(meals, key=lambda m: m.get_time()):
                text = (f"🍽️ {meal.get_time()}–{meal.get_end_time_str()} "
                f"({meal.get_duration_minutes()} דק')")
                ctk.CTkLabel(self.meals_frame, text=text, text_color="white",
                font=("Arial", 12)).pack(anchor="w", pady=2)

        self.render_history()

    # -----------------------------------------------------
    # לוגיקת שתייה
    # -----------------------------------------------------

    def on_renew_settings(self) -> None:
        """Approves the current settings for one more month, without changing them."""
        current = load_settings()
        save_settings(current, current)  # identical values -> extend_by_one_month
        self.agent_status_label.configure(
            text=f"ההגדרות אושרו עד {self._short_date(load_settings().get_valid_until())}"
        )
        self.refresh_home()

    def on_log_drink(self, amount: int) -> None:
        log_drink(amount)
        self.refresh_home()

    def on_log_custom_drink(self) -> None:
        value = self.custom_amount_entry.get().strip()
        if not value.isdigit() or int(value) <= 0:
            self.custom_amount_entry.configure(border_color="red")
            return  # לא הגיוני — לא שולחים
        log_drink(int(value))
        self.custom_amount_entry.delete(0, "end")
        self.custom_amount_entry.configure(border_color=TURQUOISE)
        self.refresh_home()

    def on_add_meal(self) -> None:
        """Validates the meal form and saves the meal if it is valid."""
        time_str, duration, error = validate_meal_input(
            self.meal_time_entry.get(), self.meal_duration_entry.get()
        )
        if error:
            self.meal_error_label.configure(text=error)
            return  # invalid input - nothing is saved

        add_meal(time_str, duration)

        # Reset the form for the next meal
        self.meal_time_entry.delete(0, "end")
        self.meal_duration_entry.delete(0, "end")
        self.meal_duration_entry.insert(0, "30")
        self.meal_error_label.configure(text="")
        self.refresh_home()

    # -----------------------------------------------------
    # Automatic Gemini check (runs in a background thread)
    # -----------------------------------------------------

    def scheduled_check(self) -> None:
        """Runs one check, then schedules the next one by check_interval_minutes."""
        self.run_check_now()
        interval = load_settings().get_check_interval_minutes()
        self.after(interval * 60_000, self.scheduled_check)

    def run_check_now(self) -> None:
        """Starts one agent check in a background thread, so the window never freezes."""
        if self.agent_running:
            return  # a check is already running - do not start a second one
        self.agent_running = True
        self.agent_status_label.configure(text="בודק עם Gemini...")
        threading.Thread(target=self._agent_worker, daemon=True).start()

    def _agent_worker(self) -> None:
        """Runs inside the background thread.
        Never touches widgets - it only puts the result in the queue."""
        try:
            result = run_agent()
        except Exception as e:
            result = {"notified": False, "message": None, "summary": f"שגיאה בבדיקה: {e}"}
        self.agent_queue.put(result)

    def poll_agent_queue(self) -> None:
        """Checks the queue every second (in the main thread) and shows any result."""
        try:
            while True:
                result = self.agent_queue.get_nowait()
                self.agent_running = False
                self.show_agent_result(result)
        except queue.Empty:
            pass  # nothing new in the queue
        self.after(1000, self.poll_agent_queue)

    def show_agent_result(self, result: dict) -> None:
        """Shows the check summary on the status line and refreshes the home screen."""
        self.agent_status_label.configure(text=result["summary"])
        self.refresh_home()

    # -----------------------------------------------------
    # היסטוריה — עם הגבלת דפדוף לעתיד
    # -----------------------------------------------------

    def set_history_view(self, view: str) -> None:
        self.history_view = view
        self.history_offset = 0
        self.update_view_buttons()
        self.render_history()

    def update_view_buttons(self) -> None:
        for view, btn in self.view_buttons.items():
            if view == self.history_view:
                btn.configure(fg_color=TURQUOISE, text_color="#083344")
            else:
                btn.configure(fg_color="#1a6b82", text_color="#cffafe")

    def shift_history(self, direction: int) -> None:
        """direction: 1 = אחורה בזמן, -1 = קדימה (לא מעבר להווה)."""
        new_offset = self.history_offset + direction
        if new_offset < 0:
            return  # חסום — אין דפדוף לעתיד
        self.history_offset = new_offset
        self.render_history()

    def render_history(self) -> None:
        page = get_history_page(self.history_view, self.history_offset)

        for widget in self.history_row.winfo_children():
            widget.destroy()

        days = page["days"]
        columns = HISTORY_COLUMNS[self.history_view]
        rows = (len(days) + columns - 1) // columns  # round up

        # Equal-width columns; in the month view the rows also stretch to fill the height
        for col in range(max(HISTORY_COLUMNS.values())):
            self.history_row.grid_columnconfigure(
                col, weight=1 if col < columns else 0, uniform="day" if col < columns else ""
            )
        for row in range(6):
            stretch = self.history_view == "month" and row < rows
            self.history_row.grid_rowconfigure(row, weight=1 if stretch else 0)

        today_str = datetime.now().strftime("%Y-%m-%d")
        for index, day in enumerate(days):
            is_today = day["date"] == today_str
            label_text = "היום" if is_today else self._short_date(day["date"])

            if day.get("no_data"):
                # The app was not used on this day - a dash, no amount
                color = "#4a6b73"
                icon = "–"
                amount_text = ""
            else:
                color = TURQUOISE if is_today else ("#3a9cae" if day["goal_met"] else "#127086")
                icon = "✓" if day["goal_met"] else "✗"
                amount_text = f"{day['total_ml']}"
                if self.history_view == "day":
                    amount_text += " מ״ל"  # wide cards have room for the unit

            card = ctk.CTkFrame(self.history_row, fg_color=color, corner_radius=10)
            card.grid(row=index // columns, column=index % columns,
                      sticky="nsew", padx=3, pady=3)
            amount_color = "#083344" if is_today else "#cffafe"

            if self.history_view == "month":
                # Compact cards (30 must fit): the ✓/✗ and the amount share one line
                ctk.CTkLabel(card, text=label_text, font=("Arial", 10),
                             text_color="white", height=16).pack(pady=(3, 0))
                ctk.CTkLabel(card, text=f"{icon} {amount_text}".strip(),
                             font=("Arial", 11, "bold"), text_color=amount_color,
                             height=16).pack(expand=True, pady=(0, 3))
            else:
                ctk.CTkLabel(card, text=label_text, font=("Arial", 11),
                             text_color="white", height=20).pack(pady=(4, 0))
                ctk.CTkLabel(card, text=icon, font=("Arial", 16, "bold"),
                             text_color="white").pack(expand=True)
                ctk.CTkLabel(card, text=amount_text, font=("Arial", 11, "bold"),
                             text_color=amount_color, height=20).pack(pady=(0, 6))

        # הגבלת כפתורי ניווט — אין דפדוף לעתיד, ואין דפדוף מעבר לנתונים קיימים
        self.btn_newer.configure(state="normal" if page["has_newer"] else "disabled")
        self.btn_older.configure(state="normal" if page["has_older"] else "disabled")

        if self.history_offset == 0:
            range_text = f"{len(days)} הימים האחרונים"
        else:
            # days[0] is the newest day on the page, days[-1] the oldest
            range_text = f"{self._short_date(days[-1]['date'])} – {self._short_date(days[0]['date'])}"
        self.history_range_label.configure(text=range_text)

    @staticmethod
    def _short_date(date_str: str) -> str:
        """Turns '2026-12-08' into '08.12'."""
        return f"{date_str[8:10]}.{date_str[5:7]}"

    # -----------------------------------------------------
    # מסך הגדרות — עם הגבלה: שמירה רק אם היה שינוי
    # -----------------------------------------------------

    def build_settings_screen(self):
        top = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        top.pack(fill="x", pady=(0, 16))
        ctk.CTkButton(top, text="→", width=36, command=self.show_home,
                      fg_color="#1a6b82").pack(side="left")
        ctk.CTkLabel(top, text="הגדרות", font=("Arial", 18, "bold"),
                     text_color="white").pack(side="left", padx=10)

        ctk.CTkLabel(self.settings_frame, text="יעד יומי (מ״ל)",
                     text_color="#a5f3fc").pack(anchor="w")
        self.goal_slider = ctk.CTkSlider(self.settings_frame, from_=1000, to=4000,
                                         number_of_steps=30, progress_color=TURQUOISE,
                                         command=lambda v: self.on_form_changed())
        self.goal_slider.pack(fill="x", pady=(4, 4))
        self.goal_value_label = ctk.CTkLabel(self.settings_frame, text="", text_color="white")
        self.goal_value_label.pack(pady=(0, 12))

        hours_row = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        hours_row.pack(fill="x", pady=(0, 12))
        self.start_entry = ctk.CTkEntry(hours_row, width=100)
        self.start_entry.pack(side="left", expand=True, padx=4)
        self.end_entry = ctk.CTkEntry(hours_row, width=100)
        self.end_entry.pack(side="left", expand=True, padx=4)
        self.start_entry.bind("<KeyRelease>", lambda e: self.on_form_changed())
        self.end_entry.bind("<KeyRelease>", lambda e: self.on_form_changed())

        ctk.CTkLabel(self.settings_frame, text="כלל אחר (אופציונלי)",
                     text_color="#a5f3fc").pack(anchor="w", pady=(8, 4))
        self.other_rule_entry = ctk.CTkEntry(self.settings_frame,
                                             placeholder_text="לדוגמה: תזכורת לפני שינה")
        self.other_rule_entry.pack(fill="x", pady=(0, 16))
        self.other_rule_entry.bind("<KeyRelease>", lambda e: self.on_form_changed())

        self.save_button = ctk.CTkButton(
            self.settings_frame, text="שמור שינויים", fg_color=TURQUOISE,
            text_color="#083344", state="disabled", command=self.on_save_settings
        )
        self.save_button.pack(fill="x")

    def load_settings_into_form(self) -> None:
        """טוען את ההגדרות הנוכחיות ושומר אותן כ'מצב מקורי' להשוואה."""
        self.original_settings = load_settings()

        self.goal_slider.set(self.original_settings.get_daily_goal_ml())
        self.goal_value_label.configure(text=str(self.original_settings.get_daily_goal_ml()))

        self.start_entry.delete(0, "end")
        self.start_entry.insert(0, self.original_settings.get_active_start())
        self.end_entry.delete(0, "end")
        self.end_entry.insert(0, self.original_settings.get_active_end())

        self.other_rule_entry.delete(0, "end")
        try:
            self.other_rule_entry.insert(0, self.original_settings.get_another_rule())
        except ValueError:
            pass  # אין כלל אחר מוגדר — משאירים ריק

        self.update_save_button(changed=False)  # nothing changed yet

    def on_form_changed(self) -> None:
        """מזהה אם הטופס שונה מהמצב המקורי, ומאפשר/חוסם שמירה בהתאם."""
        self.goal_value_label.configure(text=str(int(self.goal_slider.get())))

        changed = (
                int(self.goal_slider.get()) != self.original_settings.get_daily_goal_ml() or
                self.start_entry.get() != self.original_settings.get_active_start() or
                self.end_entry.get() != self.original_settings.get_active_end() or
                self.other_rule_entry.get() != self._safe_original_rule()
        )
        self.update_save_button(changed)

    def update_save_button(self, changed: bool) -> None:
        """Save is allowed when something changed, or when the settings expired
        (then saving the same values approves them for another month)."""
        if changed:
            self.save_button.configure(state="normal", text="שמור שינויים")
        elif self.original_settings.is_expired():
            self.save_button.configure(state="normal", text="אשר את ההגדרות לחודש נוסף")
        else:
            self.save_button.configure(state="disabled", text="שמור שינויים")

    def _safe_original_rule(self) -> str:
        try:
            return self.original_settings.get_another_rule()
        except ValueError:
            return ""

    def on_save_settings(self) -> None:
        new_settings = Settings(
            daily_goal_ml=int(self.goal_slider.get()),
            check_interval_minutes=self.original_settings.get_check_interval_minutes(),
            active_start=self.start_entry.get(),
            active_end=self.end_entry.get(),
            no_drink_before_meal_minutes=self.original_settings.get_no_drink_before_meal_minutes(),
            no_drink_after_meal_minutes=self.original_settings.get_no_drink_after_meal_minutes(),
            another_rule=self.other_rule_entry.get() or None
        )
        save_settings(new_settings, self.original_settings)
        self.load_settings_into_form()  # רענון — הכפתור יחסם שוב עד לשינוי הבא


if __name__ == "__main__":
    app = DrinkAgentApp()
    app.mainloop()
