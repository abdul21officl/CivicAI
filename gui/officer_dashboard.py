"""
officer_dashboard.py
----------------------
Officer workspace: view complaints assigned/relevant to their
department, Accept/Reject (with reason), update status through the
workflow, upload before/after photos, and close complaints.

Important: the AI fake-complaint label is shown purely as an advisory
badge - the Officer always makes the final Accept/Reject call, per
project requirements.

================================================================================
UI REDESIGN NOTE (v2 - Officer Command Center)
================================================================================
This file has been visually redesigned ONLY. Every backend call is the
exact same call, with the exact same arguments, as the original build:

    Complaint.list_all / get_by_id / accept / reject / update_status /
    set_before_photo / set_after_photo_and_verify / close
    User.get_by_id
    send_status_update_email / send_in_progress_email / send_completion_review_email

No database schema, AI pipeline, authentication, email service, weather
API, map API, or navigation code was touched. The premium "Dark Blue
Glassmorphism" design system used here (colors #07142A / #152238 /
#2563EB / #38BDF8, glass cards, hover glow, fade-ins, animated
counters/bars) is imported unchanged from gui/dashboard_theme.py - the
exact same shared theme module the Citizen Dashboard already uses -
so the Officer Dashboard now looks like part of the same premium
product without altering that module or the Citizen Dashboard file.
================================================================================
"""

import os
import shutil
import threading
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

try:
    from tkintermapview import TkinterMapView
    TKINTERMAPVIEW_IMPORT_ERROR = None
except ImportError as _tkintermapview_import_error:  # pragma: no cover - env dependent
    TkinterMapView = None
    TKINTERMAPVIEW_IMPORT_ERROR = _tkintermapview_import_error

# --- CivicAI: send an app-identifying User-Agent to the map tile server -----
# tkintermapview hardcodes User-Agent "TkinterMapView". OpenStreetMap's tile
# usage policy requires an application-identifying User-Agent and blocks
# generic library ones (this is the HTTP 403 shown on the map). Only the
# User-Agent header is replaced; all other arguments pass through untouched.
if TkinterMapView is not None:
    try:
        import sys as _sys
        import types as _types
        _tmv_mod = _sys.modules[TkinterMapView.__module__]
        if not hasattr(_tmv_mod.requests, "_civicai_patched"):  # safe to repeat
            _orig_requests = _tmv_mod.requests
            _TILE_UA = "CivicAI-Palani/1.0 (college project)"

            def _civicai_tile_get(url, **kwargs):
                headers = dict(kwargs.pop("headers", None) or {})
                headers["User-Agent"] = _TILE_UA
                return _orig_requests.get(url, headers=headers, **kwargs)

            _tmv_mod.requests = _types.SimpleNamespace(
                get=_civicai_tile_get,
                exceptions=_orig_requests.exceptions,
                _civicai_patched=True,
            )
    except Exception as _map_ua_error:
        print(f"[MAP WARNING] Could not set tile User-Agent: {_map_ua_error}")
# ---------------------------------------------------------------------------

import config
from gui import dashboard_theme as dt
from database.db_manager import get_db
from models.complaint import Complaint
from models.user import User
from utils.email_service import (
    send_status_update_email,
    send_in_progress_email,
    send_completion_review_email,
)
from utils.weather_service import fetch_live_palani_weather
from utils.location_service import request_location_permission
from gui.theme_settings_widget import build_theme_settings_card

ACTIVE_STATUSES = ("Received", "Verified", "Assigned", "In Progress")


class OfficerDashboard(ctk.CTkFrame):
    def __init__(self, master, officer, on_logout, location_permission_granted=False):
        super().__init__(master, fg_color=dt.BG)
        self.officer = officer
        self.on_logout = on_logout
        # Only gates whether live weather auto-refreshes on load - never
        # changes the city/coordinates (always Palani), exactly like the
        # Citizen Dashboard's Disaster Alert tab.
        self.location_permission_granted = location_permission_granted

        self.selected_complaint_id = None
        self.table_status_filter = "All"

        self._notif_popup = None

        self._build_topbar()
        self._build_scroll_body()

    # ==================================================================
    # 1) PREMIUM TOP HEADER
    # ==================================================================
    def _build_topbar(self):
        bar = dt.card(self, radius=0, fg_color=dt.CARD, border_width=0, height=76)
        bar.pack(fill="x", side="top")
        bar.pack_propagate(False)

        # Brand / identity (left)
        left = ctk.CTkFrame(bar, fg_color="transparent")
        left.pack(side="left", padx=(22, 10), pady=10)
        ctk.CTkLabel(left, text="\U0001F6E1\uFE0F", font=dt.FONT_ICON_XL,
                     text_color=dt.ACCENT).pack(side="left", padx=(0, 12))
        brand_col = ctk.CTkFrame(left, fg_color="transparent")
        brand_col.pack(side="left")
        ctk.CTkLabel(brand_col, text=f"{config.APP_NAME}", font=dt.FONT_H1,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(brand_col, text="Officer Command Center", font=dt.FONT_SMALL,
                     text_color=dt.ACCENT, anchor="w").pack(anchor="w")

        # Actions / identity (right)
        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.pack(side="right", padx=22, pady=10)

        ctk.CTkButton(
            right, text="\u23FB  Logout", command=self.on_logout, width=104, height=40,
            corner_radius=dt.RADIUS_SM, fg_color="transparent", hover_color=dt.CARD_HOVER,
            text_color=dt.DANGER, border_width=1, border_color=dt.DANGER, font=dt.FONT_BUTTON,
        ).pack(side="right", padx=(14, 0))

        # Officer identity chip
        id_card = dt.card(right, radius=dt.RADIUS_PILL, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        id_card.pack(side="right", padx=(14, 0))
        id_row = ctk.CTkFrame(id_card, fg_color="transparent")
        id_row.pack(padx=(6, 14), pady=6)
        ctk.CTkLabel(id_row, text="", image=dt.initials_avatar(self._initials()),
                     width=36, height=36).pack(side="left", padx=(0, 10))
        name_col = ctk.CTkFrame(id_row, fg_color="transparent")
        name_col.pack(side="left")
        ctk.CTkLabel(name_col, text=self.officer.full_name, font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(name_col, text=self.officer.department, font=dt.FONT_SMALL,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w")

        # Settings (Theme Mode) - scrolls the page down to the Settings
        # section built in _build_scroll_body() below.
        settings_btn = ctk.CTkButton(
            right, text="\u2699", width=40, height=40, corner_radius=20,
            fg_color=dt.CARD_ALT, hover_color=dt.CARD_HOVER, text_color=dt.TEXT,
            font=(dt.FONT_FAMILY, 16), command=self._scroll_to_settings,
        )
        settings_btn.pack(side="right", padx=(14, 0))

        # Notification bell with live badge count
        bell_wrap = ctk.CTkFrame(right, fg_color="transparent", width=40, height=40)
        bell_wrap.pack(side="right", padx=(14, 0))
        bell_wrap.pack_propagate(False)
        self.bell_btn = ctk.CTkButton(
            bell_wrap, text="\U0001F514", width=40, height=40, corner_radius=20,
            fg_color=dt.CARD_ALT, hover_color=dt.CARD_HOVER, text_color=dt.TEXT,
            font=(dt.FONT_FAMILY, 16), command=self._toggle_notifications_popup,
        )
        self.bell_btn.pack(fill="both", expand=True)
        self.bell_badge = ctk.CTkLabel(
            bell_wrap, text="0", font=(dt.FONT_FAMILY, 9, "bold"), text_color="white",
            fg_color=dt.DANGER, corner_radius=8, width=16, height=16,
        )
        self.bell_badge.place(relx=1.0, rely=0.0, anchor="ne")

        # Subtle accent hairline under the header
        ctk.CTkFrame(self, height=2, fg_color=dt.ACCENT, corner_radius=0).pack(fill="x", side="top")

    def _scroll_to_settings(self):
        """Scrolls the page down to the Settings (Theme Mode) section built
        in _build_scroll_body(). Best-effort only - if the layout hasn't
        finished rendering yet for any reason, this simply does nothing
        rather than raising."""
        try:
            self.outer.update_idletasks()
            canvas = self.outer._parent_canvas
            total_height = canvas.bbox("all")[3]
            target_y = self.settings_section.winfo_y()
            fraction = max(0.0, min(1.0, target_y / total_height)) if total_height else 0.0
            canvas.yview_moveto(fraction)
        except Exception as e:
            print(f"[UI WARNING] Could not scroll to Settings: {e}")

    def _initials(self):
        parts = (self.officer.full_name or "O").split()
        letters = "".join(p[0] for p in parts[:2] if p)
        return letters.upper() or "O"

    # ==================================================================
    # SCROLLABLE PAGE BODY
    # ==================================================================
    def _build_scroll_body(self):
        outer = ctk.CTkScrollableFrame(self, fg_color=dt.BG)
        outer.pack(fill="both", expand=True, padx=18, pady=18)
        outer.grid_columnconfigure(0, weight=1)
        self.outer = outer

        row = 0
        self._build_welcome_card(outer).grid(row=row, column=0, sticky="nsew", pady=(0, 18)); row += 1

        self.stats_container = ctk.CTkFrame(outer, fg_color="transparent")
        self.stats_container.grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1

        self._build_quick_actions(outer).grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1

        # ---- Settings (Theme Mode) - shared widget, reused (not
        # duplicated) across every dashboard. See gui/theme_settings_widget.py.
        settings_section = ctk.CTkFrame(outer, fg_color="transparent")
        settings_section.grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1
        self.settings_section = settings_section
        dt.section_title(settings_section, "Settings", "Personalize how CivicAI looks for you.").pack(
            anchor="w", pady=(0, 12))
        build_theme_settings_card(settings_section, self.master).pack(fill="x")

        self.notif_section_container = ctk.CTkFrame(outer, fg_color="transparent")
        self.notif_section_container.grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1

        # ---- Complaint Management Table + Detail ----
        mgmt_header = ctk.CTkFrame(outer, fg_color="transparent")
        mgmt_header.grid(row=row, column=0, sticky="nsew", pady=(0, 12)); row += 1
        dt.section_title(mgmt_header, "Complaint Management",
                          f"All complaints routed to {self.officer.department}").pack(side="left")
        filt_row = ctk.CTkFrame(mgmt_header, fg_color="transparent")
        filt_row.pack(side="right")
        self.status_filter = dt.combo_box(
            filt_row, values=["All"] + config.COMPLAINT_STATUSES + ["Rejected"], width=170,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, button_color=dt.PRIMARY,
            button_hover_color=dt.PRIMARY_DARK, text_color=dt.TEXT, dropdown_fg_color=dt.CARD,
            command=self._on_filter_change,
        )
        self.status_filter.set("All")
        self.status_filter.pack(side="left", padx=(0, 8))
        dt.ghost_button(filt_row, "Refresh", width=100, height=36,
                         command=self._refresh_all_dynamic).pack(side="left")

        self.table_container = ctk.CTkFrame(outer, fg_color="transparent")
        self.table_container.grid(row=row, column=0, sticky="nsew", pady=(0, 18)); row += 1

        self.detail_container = ctk.CTkFrame(outer, fg_color="transparent")
        self.detail_container.grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1

        # ---- Emergency + Citizen Requests split ----
        split1 = ctk.CTkFrame(outer, fg_color="transparent")
        split1.grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1
        split1.grid_columnconfigure(0, weight=1)
        split1.grid_columnconfigure(1, weight=1)
        self.emergency_container = ctk.CTkFrame(split1, fg_color="transparent")
        self.emergency_container.grid(row=0, column=0, sticky="nsew", padx=(0, 11))
        self.citizen_requests_container = ctk.CTkFrame(split1, fg_color="transparent")
        self.citizen_requests_container.grid(row=0, column=1, sticky="nsew", padx=(11, 0))

        # ---- Department Analytics ----
        self.analytics_container = ctk.CTkFrame(outer, fg_color="transparent")
        self.analytics_container.grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1

        # ---- Map + Weather split ----
        split2 = ctk.CTkFrame(outer, fg_color="transparent")
        split2.grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1
        split2.grid_columnconfigure(0, weight=1)
        split2.grid_columnconfigure(1, weight=1)
        self._build_map_card(split2).grid(row=0, column=0, sticky="nsew", padx=(0, 11))
        self.weather_container = ctk.CTkFrame(split2, fg_color="transparent")
        self.weather_container.grid(row=0, column=1, sticky="nsew", padx=(11, 0))

        self._build_footer(outer).grid(row=row, column=0, sticky="nsew", pady=(4, 4)); row += 1

        self._refresh_all_dynamic()
        self._build_weather_panel()
        self._tick_clock()

    def _tick_clock(self):
        if hasattr(self, "_clock_lbl") and self._clock_lbl.winfo_exists():
            now = datetime.now()
            self._clock_date_lbl.configure(text=now.strftime("%A, %d %B %Y"))
            self._clock_lbl.configure(text=now.strftime("%I:%M:%S %p"))
            self.after(1000, self._tick_clock)

    # ==================================================================
    # 2) WELCOME OFFICER CARD
    # ==================================================================
    def _build_welcome_card(self, parent):
        hour = datetime.now().hour
        greeting = "Good Morning" if hour < 12 else ("Good Afternoon" if hour < 17 else "Good Evening")

        outer = dt.card(parent, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.ACCENT, border_width=2)
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_columnconfigure(1, weight=0)
        dt.fade_in(outer)

        left = ctk.CTkFrame(outer, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=28, pady=26)
        ctk.CTkLabel(left, text=f"{greeting}, Officer", font=dt.FONT_H2, text_color=dt.TEXT_MUTED,
                     anchor="w").pack(anchor="w")
        ctk.CTkLabel(left, text=self.officer.full_name, font=dt.FONT_DISPLAY, text_color=dt.ACCENT,
                     anchor="w").pack(anchor="w", pady=(2, 6))
        ctk.CTkLabel(left, text=f"\U0001F3E2 {self.officer.department}", font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(left, text=f"Officer ID: {self.officer.officer_id}", font=dt.FONT_SMALL,
                     text_color=dt.TEXT_FAINT, anchor="w").pack(anchor="w", pady=(4, 0))

        right = ctk.CTkFrame(outer, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e", padx=28, pady=26)
        self._clock_date_lbl = ctk.CTkLabel(right, text="", font=dt.FONT_BODY_BOLD,
                                             text_color=dt.TEXT, anchor="e")
        self._clock_date_lbl.pack(anchor="e")
        self._clock_lbl = ctk.CTkLabel(right, text="", font=dt.FONT_H1, text_color=dt.ACCENT, anchor="e")
        self._clock_lbl.pack(anchor="e", pady=(2, 6))
        cached = self._get_cached_weather() or {}
        temp = self._fmt(cached.get("temperature_c"), "\u00b0C")
        cond = cached.get("condition") or "\u2014"
        ctk.CTkLabel(right, text=f"\U0001F324  {temp}  \u00b7  {cond}  \u00b7  {config.PALANI_CITY_NAME}",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, anchor="e").pack(anchor="e")
        return outer

    # ==================================================================
    # DATA HELPERS
    # ==================================================================
    def _dept_complaints(self, status_filter=None):
        return Complaint.list_all(status_filter=status_filter, department_filter=self.officer.department)

    def _dept_stats(self):
        complaints = self._dept_complaints()
        total = len(complaints)
        pending = sum(1 for c in complaints if c["status"] == "Received")
        active = sum(1 for c in complaints if c["status"] in ("Verified", "Assigned", "In Progress"))
        completed = sum(1 for c in complaints if c["status"] == "Completed")
        critical = sum(
            1 for c in complaints
            if c["status"] in ACTIVE_STATUSES and (c.get("severity") == "Critical" or c.get("priority") == "Urgent")
        )
        return {
            "complaints": complaints, "total": total, "pending": pending,
            "active": active, "completed": completed, "critical": critical,
        }

    @staticmethod
    def _is_today(created_at):
        if not created_at:
            return False
        try:
            return datetime.fromisoformat(str(created_at)).date() == datetime.now().date()
        except ValueError:
            return str(created_at)[:10] == datetime.now().strftime("%Y-%m-%d")

    # ==================================================================
    # 3) STATISTICS CARDS
    # ==================================================================
    def _refresh_stats(self):
        for w in self.stats_container.winfo_children():
            w.destroy()

        stats = self._dept_stats()
        wrap = self.stats_container
        for c in range(5):
            wrap.grid_columnconfigure(c, weight=1)

        cards = [
            ("\U0001F4CB", "Total Complaints", stats["total"], dt.ACCENT),
            ("\u23F3", "Awaiting Review", stats["pending"], dt.WARNING),
            ("\U0001F504", "Active / In Progress", stats["active"], "#FB923C"),
            ("\u2705", "Completed", stats["completed"], dt.SUCCESS),
            ("\U0001F6A8", "Critical / Urgent", stats["critical"], dt.DANGER),
        ]
        for i, (icon_text, label, value, color) in enumerate(cards):
            c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            dt.bind_hover(c, base_border=dt.BORDER, hover_border=color)
            dt.fade_in(c)

            top = ctk.CTkFrame(c, fg_color="transparent")
            top.pack(fill="x", padx=16, pady=(16, 0))
            ctk.CTkLabel(top, text=icon_text, font=dt.FONT_ICON_LG, text_color=color).pack(side="left")
            ctk.CTkLabel(top, text="\u25CF", font=(dt.FONT_FAMILY, 10), text_color=color).pack(side="right")

            num_lbl = ctk.CTkLabel(c, text="0", font=dt.FONT_STAT, text_color=dt.TEXT, anchor="w")
            num_lbl.pack(anchor="w", padx=16, pady=(6, 0))
            dt.animate_count(num_lbl, value)

            ctk.CTkLabel(c, text=label, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         anchor="w").pack(anchor="w", padx=16, pady=(0, 16))

    # ==================================================================
    # 5) QUICK ACTION CARDS
    # ==================================================================
    def _build_quick_actions(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        dt.section_title(wrap, "Quick Actions", "Jump straight to what needs attention").pack(
            anchor="w", pady=(0, 12))

        grid = ctk.CTkFrame(wrap, fg_color="transparent")
        grid.pack(fill="x")
        for c in range(4):
            grid.grid_columnconfigure(c, weight=1)

        actions = [
            ("\U0001F504", "Refresh Dashboard", "Reload every panel", self._refresh_all_dynamic),
            ("\u23F3", "Awaiting Review", "Show only new complaints", lambda: self._quick_filter("Received")),
            ("\U0001F6A8", "Critical Queue", "Jump to urgent cases", lambda: self._quick_filter("__critical__")),
            ("\U0001F324", "Refresh Weather", "Pull latest live conditions", self._on_refresh_weather),
        ]
        for i, (icon_text, title, subtitle, cmd) in enumerate(actions):
            card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER, height=110)
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            card.grid_propagate(False)
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT,
                          base_fg=dt.CARD, hover_fg=dt.CARD_HOVER)
            dt.fade_in(card)

            ctk.CTkLabel(card, text=icon_text, font=dt.FONT_ICON_XL, text_color=dt.ACCENT).pack(pady=(16, 2))
            ctk.CTkLabel(card, text=title, font=dt.FONT_BODY_BOLD, text_color=dt.TEXT).pack()
            ctk.CTkLabel(card, text=subtitle, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(pady=(2, 0))

            for w in (card, *card.winfo_children()):
                w.bind("<Button-1>", lambda _e, f=cmd: f())
                try:
                    w.configure(cursor="hand2")
                except Exception:
                    pass
        return wrap

    def _quick_filter(self, value):
        if value == "__critical__":
            self.table_status_filter = "__critical__"
            self.status_filter.set("All")
        else:
            self.table_status_filter = "All"
            self.status_filter.set(value)
        self._refresh_table()

    def _on_filter_change(self, _value=None):
        self.table_status_filter = "All"
        self._refresh_table()

    # ==================================================================
    # 11) NOTIFICATIONS (in-page card + header bell popup)
    # ==================================================================
    def _build_notifications(self):
        items = self._notification_items()
        return items

    def _notification_items(self):
        stats = self._dept_stats()
        today_new = sum(1 for c in stats["complaints"] if self._is_today(c.get("created_at")))
        items = []
        if stats["critical"] > 0:
            items.append(("\U0001F6A8", f"{stats['critical']} critical / urgent complaint(s) need immediate attention.", dt.DANGER))
        if stats["pending"] > 0:
            items.append(("\u23F3", f"{stats['pending']} complaint(s) awaiting your review.", dt.WARNING))
        if today_new > 0:
            items.append(("\U0001F4E5", f"{today_new} new complaint(s) received today in {self.officer.department}.", dt.ACCENT))
        if stats["active"] > 0:
            items.append(("\U0001F504", f"{stats['active']} complaint(s) currently in progress.", "#FB923C"))
        if not items:
            items.append(("\u2705", "All caught up - no pending actions right now.", dt.SUCCESS))
        return items

    def _refresh_notifications(self):
        for w in self.notif_section_container.winfo_children():
            w.destroy()
        wrap = self.notif_section_container
        dt.section_title(wrap, "Notifications", "Live alerts for your department").pack(anchor="w", pady=(0, 12))

        c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)

        items = self._notification_items()
        actionable = sum(1 for i in items if i[2] in (dt.DANGER, dt.WARNING))
        self.bell_badge.configure(text=str(actionable))
        try:
            if actionable == 0:
                self.bell_badge.place_forget()
            else:
                self.bell_badge.place(relx=1.0, rely=0.0, anchor="ne")
        except Exception:
            pass

        for icon_text, message, color in items:
            row = ctk.CTkFrame(c, fg_color="transparent")
            row.pack(fill="x", padx=18, pady=8)
            ctk.CTkLabel(row, text=icon_text, font=(dt.FONT_FAMILY, 18), text_color=color).pack(side="left", padx=(0, 12))
            ctk.CTkLabel(row, text=message, font=dt.FONT_BODY, text_color=dt.TEXT, anchor="w",
                         wraplength=760, justify="left").pack(side="left", fill="x", expand=True)
        ctk.CTkFrame(c, height=6, fg_color="transparent").pack()

    def _toggle_notifications_popup(self):
        if self._notif_popup is not None and self._notif_popup.winfo_exists():
            self._notif_popup.destroy()
            self._notif_popup = None
            return
        self._notif_popup = _NotificationPopup(self, self.bell_btn, self._notification_items())

    # ==================================================================
    # 4) COMPLAINT MANAGEMENT TABLE
    # ==================================================================
    def _refresh_table(self):
        for w in self.table_container.winfo_children():
            w.destroy()

        card = dt.card(self.table_container, fg_color=dt.CARD, border_color=dt.BORDER)
        card.pack(fill="both", expand=True)
        dt.fade_in(card)

        if self.table_status_filter == "__critical__":
            complaints = [
                c for c in self._dept_complaints()
                if c["status"] in ACTIVE_STATUSES and (c.get("severity") == "Critical" or c.get("priority") == "Urgent")
            ]
        else:
            status = self.status_filter.get()
            status_filter = None if status == "All" else status
            complaints = self._dept_complaints(status_filter=status_filter)

        cols = ("Complaint", "Category", "Severity", "Priority", "Status", "")
        weights = (3, 2, 1, 1, 2, 1)
        header = ctk.CTkFrame(card, fg_color=dt.CARD_ALT, corner_radius=0)
        header.pack(fill="x", padx=1, pady=(1, 0))
        for i, w in enumerate(weights):
            header.grid_columnconfigure(i, weight=w)
        for i, name in enumerate(cols):
            ctk.CTkLabel(header, text=name, font=dt.FONT_SMALL_BOLD, text_color=dt.TEXT_MUTED,
                         anchor="w").grid(row=0, column=i, sticky="w", padx=14, pady=10)

        body = ctk.CTkScrollableFrame(card, fg_color="transparent", height=340)
        body.pack(fill="both", expand=True, padx=1, pady=(0, 1))

        if not complaints:
            ctk.CTkLabel(body, text="No complaints found for this filter.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(pady=30)
            return

        for c_row in complaints:
            row_frame = ctk.CTkFrame(body, fg_color="transparent", cursor="hand2")
            row_frame.pack(fill="x")
            for i, w in enumerate(weights):
                row_frame.grid_columnconfigure(i, weight=w)

            title_text = c_row["ai_title"] or c_row["category"]
            ctk.CTkLabel(row_frame, text=title_text, font=dt.FONT_BODY, text_color=dt.TEXT,
                         anchor="w", wraplength=260, justify="left").grid(
                row=0, column=0, sticky="w", padx=14, pady=10)
            ctk.CTkLabel(row_frame, text=c_row["category"], font=dt.FONT_BODY, text_color=dt.TEXT_MUTED,
                         anchor="w").grid(row=0, column=1, sticky="w", padx=14)
            dt.pill(row_frame, c_row["severity"], bg=self._severity_color(c_row["severity"])).grid(
                row=0, column=2, sticky="w", padx=14)
            ctk.CTkLabel(row_frame, text=c_row["priority"], font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         anchor="w").grid(row=0, column=3, sticky="w", padx=14)
            dt.pill(row_frame, c_row["status"], bg=dt.status_color(c_row["status"])).grid(
                row=0, column=4, sticky="w", padx=14, pady=6)
            dt.ghost_button(row_frame, "View", width=76, height=30,
                             command=lambda cid=c_row["complaint_id"]: self._select_complaint(cid)).grid(
                row=0, column=5, sticky="e", padx=14, pady=6)

            for w in row_frame.winfo_children():
                w.bind("<Button-1>", lambda _e, cid=c_row["complaint_id"]: self._select_complaint(cid))
            row_frame.bind("<Button-1>", lambda _e, cid=c_row["complaint_id"]: self._select_complaint(cid))

            ctk.CTkFrame(body, height=1, fg_color=dt.BORDER).pack(fill="x", padx=14)

    @staticmethod
    def _severity_color(level):
        mapping = {"Low": dt.SUCCESS, "Medium": dt.WARNING, "High": "#FB923C", "Critical": dt.DANGER}
        return mapping.get(level, dt.TEXT_MUTED)

    def _select_complaint(self, complaint_id):
        self.selected_complaint_id = complaint_id
        self._refresh_detail()

    # ==================================================================
    # COMPLAINT DETAIL + OFFICER ACTIONS
    # ==================================================================
    def _refresh_detail(self):
        for w in self.detail_container.winfo_children():
            w.destroy()
        wrap = self.detail_container

        dt.section_title(wrap, "Complaint Workspace", "Review details and take action").pack(
            anchor="w", pady=(0, 12))

        card = dt.card(wrap, fg_color=dt.CARD, border_color=dt.ACCENT if self.selected_complaint_id else dt.BORDER)
        card.pack(fill="both", expand=True)
        dt.fade_in(card)

        if not self.selected_complaint_id:
            ctk.CTkLabel(card, text="Select a complaint from the table above to view full details.",
                         font=dt.FONT_BODY, text_color=dt.TEXT_MUTED).pack(pady=40)
            return

        c = Complaint.get_by_id(self.selected_complaint_id)
        if not c:
            ctk.CTkLabel(card, text="Complaint not found.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(pady=30)
            return

        scroll = ctk.CTkScrollableFrame(card, fg_color="transparent", height=430)
        scroll.pack(fill="both", expand=True, padx=20, pady=20)

        head = ctk.CTkFrame(scroll, fg_color="transparent")
        head.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(head, text=c["ai_title"] or c["category"], font=dt.FONT_H1, text_color=dt.TEXT,
                     wraplength=560, justify="left", anchor="w").pack(side="left")
        ctk.CTkLabel(scroll, text=f"Complaint ID: {c['complaint_id']}", font=dt.FONT_SMALL,
                     text_color=dt.TEXT_FAINT, anchor="w").pack(anchor="w", pady=(2, 12))

        badge_row = ctk.CTkFrame(scroll, fg_color="transparent")
        badge_row.pack(anchor="w", pady=(0, 14))
        dt.pill(badge_row, c["status"], bg=dt.status_color(c["status"])).pack(side="left", padx=(0, 8))
        dt.pill(badge_row, c["severity"], bg=self._severity_color(c["severity"])).pack(side="left", padx=(0, 8))
        dt.pill(badge_row, c["priority"], bg=dt.ACCENT_SOFT, fg=dt.ACCENT).pack(side="left", padx=(0, 8))
        dt.pill(badge_row, f"AI Trust: {c['fake_check_label']}", bg=dt.CARD_ALT, fg=dt.TEXT_MUTED).pack(side="left")

        info_grid = ctk.CTkFrame(scroll, fg_color=dt.CARD_ALT, corner_radius=dt.RADIUS_SM)
        info_grid.pack(fill="x", pady=(0, 14))
        self._info_pair(info_grid, "Category", c["category"])
        self._info_pair(info_grid, "Department", c["department"])
        self._info_pair(info_grid, "Location", c.get("full_address") or "Not provided")
        if c.get("landmark"):
            self._info_pair(info_grid, "Landmark", c["landmark"])
        if c.get("pincode"):
            self._info_pair(info_grid, "Pincode", c["pincode"])

        ctk.CTkLabel(scroll, text="AI Summary", font=dt.FONT_H2, text_color=dt.TEXT,
                     anchor="w").pack(anchor="w", pady=(14, 4))
        ctk.CTkLabel(scroll, text=c["ai_summary"] or "-", font=dt.FONT_BODY, text_color=dt.TEXT_MUTED,
                     wraplength=560, justify="left", anchor="w").pack(anchor="w")

        ctk.CTkLabel(scroll, text="Citizen Description", font=dt.FONT_H2, text_color=dt.TEXT,
                     anchor="w").pack(anchor="w", pady=(14, 4))
        ctk.CTkLabel(scroll, text=c["description"] or "-", font=dt.FONT_BODY, text_color=dt.TEXT_MUTED,
                     wraplength=560, justify="left", anchor="w").pack(anchor="w")

        if c.get("image_path"):
            ctk.CTkLabel(scroll, text=f"\U0001F4CE Attached Image: {os.path.basename(c['image_path'])}",
                         font=dt.FONT_SMALL, text_color=dt.TEXT_FAINT, anchor="w").pack(anchor="w", pady=(10, 0))

        # ---- Officer Actions ----
        ctk.CTkLabel(scroll, text="Officer Actions", font=dt.FONT_H2, text_color=dt.ACCENT,
                     anchor="w").pack(anchor="w", pady=(22, 10))

        action_row1 = ctk.CTkFrame(scroll, fg_color="transparent")
        action_row1.pack(fill="x", pady=4)
        dt.solid_button(action_row1, "Accept Complaint", width=190,
                         command=lambda: self._accept(c["complaint_id"])).pack(side="left", padx=(0, 10))
        ctk.CTkButton(action_row1, text="Reject (with Reason)", width=190, height=42,
                      corner_radius=21, fg_color="transparent", hover_color=dt.CARD_HOVER,
                      text_color=dt.DANGER, border_width=1, border_color=dt.DANGER, font=dt.FONT_BUTTON,
                      command=lambda: self._reject(c["complaint_id"])).pack(side="left")

        status_row = ctk.CTkFrame(scroll, fg_color="transparent")
        status_row.pack(fill="x", pady=10)
        ctk.CTkLabel(status_row, text="Update Status:", font=dt.FONT_BODY, text_color=dt.TEXT).pack(
            side="left", padx=(0, 10))
        self.status_dropdown = dt.combo_box(
            status_row, values=config.COMPLAINT_STATUSES, width=190, fg_color=dt.CARD_ALT,
            border_color=dt.BORDER, button_color=dt.PRIMARY, button_hover_color=dt.PRIMARY_DARK,
            text_color=dt.TEXT, dropdown_fg_color=dt.CARD,
        )
        self.status_dropdown.set(c["status"] if c["status"] in config.COMPLAINT_STATUSES else "Received")
        self.status_dropdown.pack(side="left", padx=(0, 10))
        dt.ghost_button(status_row, "Update", width=100, height=38,
                         command=lambda: self._update_status(c["complaint_id"])).pack(side="left")

        photo_row = ctk.CTkFrame(scroll, fg_color="transparent")
        photo_row.pack(fill="x", pady=10)
        dt.ghost_button(photo_row, "Upload Before Photo", width=190, height=38,
                         command=lambda: self._upload_photo(c["complaint_id"], "before")).pack(
            side="left", padx=(0, 10))
        dt.ghost_button(photo_row, "Upload After Photo (AI verify)", width=230, height=38,
                         command=lambda: self._upload_photo(c["complaint_id"], "after")).pack(side="left")

        if c.get("verification_result"):
            ctk.CTkLabel(scroll, text=f"\U0001F916 AI Before/After Verification: {c['verification_result']}",
                         font=dt.FONT_BODY, text_color=dt.ACCENT, wraplength=560,
                         justify="left", anchor="w").pack(anchor="w", pady=(10, 0))

        dt.solid_button(scroll, "Close Complaint (Mark Completed)", width=280, fg_color=dt.SUCCESS,
                         hover_color="#16A34A",
                         command=lambda: self._close(c["complaint_id"])).pack(anchor="w", pady=(18, 4))

    def _info_pair(self, parent, label, value):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=6)
        ctk.CTkLabel(row, text=label, font=dt.FONT_SMALL_BOLD, text_color=dt.TEXT_MUTED,
                     width=130, anchor="w").pack(side="left")
        ctk.CTkLabel(row, text=str(value), font=dt.FONT_BODY, text_color=dt.TEXT, anchor="w",
                     wraplength=380, justify="left").pack(side="left", fill="x", expand=True)

    # ==================================================================
    # 8) EMERGENCY COMPLAINTS PANEL
    # ==================================================================
    def _refresh_emergency(self):
        for w in self.emergency_container.winfo_children():
            w.destroy()
        wrap = self.emergency_container
        dt.section_title(wrap, "\U0001F6A8 Emergency Complaints", "Critical severity or urgent priority").pack(
            anchor="w", pady=(0, 12))

        c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.DANGER)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)

        items = [
            x for x in self._dept_complaints()
            if x["status"] in ACTIVE_STATUSES and (x.get("severity") == "Critical" or x.get("priority") == "Urgent")
        ][:6]

        if not items:
            ctk.CTkLabel(c, text="\u2705 No emergency complaints right now.", font=dt.FONT_BODY,
                         text_color=dt.SUCCESS).pack(pady=26)
            return

        for x in items:
            row = ctk.CTkFrame(c, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=8)
            title_col = ctk.CTkFrame(row, fg_color="transparent")
            title_col.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(title_col, text=x["ai_title"] or x["category"], font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT, anchor="w", wraplength=260, justify="left").pack(anchor="w")
            sub_row = ctk.CTkFrame(title_col, fg_color="transparent")
            sub_row.pack(anchor="w", pady=(4, 0))
            dt.pill(sub_row, x["severity"], bg=self._severity_color(x["severity"])).pack(side="left", padx=(0, 6))
            dt.pill(sub_row, x["priority"], bg=dt.DANGER).pack(side="left")
            dt.ghost_button(row, "Handle", width=80, height=32,
                             command=lambda cid=x["complaint_id"]: self._select_complaint(cid)).pack(side="right")
            ctk.CTkFrame(c, height=1, fg_color=dt.BORDER).pack(fill="x", padx=16)
        ctk.CTkFrame(c, height=6, fg_color="transparent").pack()

    # ==================================================================
    # 9) CITIZEN REQUESTS PANEL
    # ==================================================================
    def _refresh_citizen_requests(self):
        for w in self.citizen_requests_container.winfo_children():
            w.destroy()
        wrap = self.citizen_requests_container
        dt.section_title(wrap, "\U0001F465 Citizen Requests", "Most recently submitted in your department").pack(
            anchor="w", pady=(0, 12))

        c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)

        items = self._dept_complaints()[:6]
        if not items:
            ctk.CTkLabel(c, text="No citizen requests yet for this department.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(pady=26)
            return

        for x in items:
            row = ctk.CTkFrame(c, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=8)
            title_col = ctk.CTkFrame(row, fg_color="transparent")
            title_col.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(title_col, text=x["ai_title"] or x["category"], font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT, anchor="w", wraplength=260, justify="left").pack(anchor="w")
            ctk.CTkLabel(title_col, text=str(x.get("created_at", "\u2014"))[:16], font=dt.FONT_SMALL,
                         text_color=dt.TEXT_FAINT, anchor="w").pack(anchor="w", pady=(2, 0))
            dt.pill(row, x["status"], bg=dt.status_color(x["status"])).pack(side="right", padx=(6, 0))
            dt.ghost_button(row, "View", width=70, height=32,
                             command=lambda cid=x["complaint_id"]: self._select_complaint(cid)).pack(side="right")
            ctk.CTkFrame(c, height=1, fg_color=dt.BORDER).pack(fill="x", padx=16)
        ctk.CTkFrame(c, height=6, fg_color="transparent").pack()

    # ==================================================================
    # 10) DEPARTMENT ANALYTICS
    # ==================================================================
    def _refresh_analytics(self):
        for w in self.analytics_container.winfo_children():
            w.destroy()
        wrap = self.analytics_container
        dt.section_title(wrap, "Department Analytics",
                          f"{self.officer.department} - status & category breakdown").pack(anchor="w", pady=(0, 12))

        c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)

        complaints = self._dept_complaints()
        total = max(len(complaints), 1)

        body = ctk.CTkFrame(c, fg_color="transparent")
        body.pack(fill="x", padx=20, pady=20)

        ctk.CTkLabel(body, text="By Status", font=dt.FONT_H2, text_color=dt.TEXT, anchor="w").pack(
            anchor="w", pady=(0, 8))
        status_counts = {}
        for x in complaints:
            status_counts[x["status"]] = status_counts.get(x["status"], 0) + 1

        for status in config.COMPLAINT_STATUSES + ["Rejected"]:
            value = status_counts.get(status, 0)
            if value == 0:
                continue
            pct = value / total
            color = dt.status_color(status)
            line = ctk.CTkFrame(body, fg_color="transparent")
            line.pack(fill="x", pady=6)
            top_row = ctk.CTkFrame(line, fg_color="transparent")
            top_row.pack(fill="x")
            ctk.CTkLabel(top_row, text=f"{status}  ({value})", font=dt.FONT_BODY_BOLD, text_color=dt.TEXT,
                         anchor="w").pack(side="left")
            pct_lbl = ctk.CTkLabel(top_row, text="0%", font=dt.FONT_BODY_BOLD, text_color=color, anchor="e")
            pct_lbl.pack(side="right")
            bar = ctk.CTkProgressBar(line, height=12, corner_radius=6, progress_color=color, fg_color=dt.CARD_ALT)
            bar.pack(fill="x", pady=(6, 0))
            bar.set(0)
            dt.animate_progress(bar, pct)
            line.after(820, lambda lbl=pct_lbl, p=round(pct * 100): lbl.configure(text=f"{p}%"))

        ctk.CTkFrame(body, height=1, fg_color=dt.BORDER).pack(fill="x", pady=(10, 16))

        ctk.CTkLabel(body, text="By Category", font=dt.FONT_H2, text_color=dt.TEXT, anchor="w").pack(
            anchor="w", pady=(0, 8))
        cat_counts = {}
        for x in complaints:
            cat_counts[x["category"]] = cat_counts.get(x["category"], 0) + 1

        if not cat_counts:
            ctk.CTkLabel(body, text="No complaints yet for this department.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(anchor="w", pady=4)
        else:
            grid = ctk.CTkFrame(body, fg_color="transparent")
            grid.pack(fill="x")
            for i in range(3):
                grid.grid_columnconfigure(i, weight=1)
            for i, (cat, value) in enumerate(sorted(cat_counts.items(), key=lambda kv: -kv[1])):
                cell = dt.card(grid, fg_color=dt.CARD_ALT, border_color=dt.BORDER, radius=dt.RADIUS_SM)
                cell.grid(row=i // 3, column=i % 3, sticky="nsew", padx=6, pady=6)
                num = ctk.CTkLabel(cell, text="0", font=dt.FONT_H1, text_color=dt.ACCENT)
                num.pack(pady=(12, 0))
                dt.animate_count(num, value)
                ctk.CTkLabel(cell, text=cat, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                             wraplength=170, justify="center").pack(pady=(0, 12))

    # ==================================================================
    # 6) LIVE PALANI MAP CONTAINER
    # ==================================================================
    def _build_map_card(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")

        # ---- Header / Title Card ----------------------------------------
        header = dt.card(wrap, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        header.pack(fill="x", pady=(0, 12))
        header_row = ctk.CTkFrame(header, fg_color="transparent")
        header_row.pack(fill="x", padx=16, pady=12)
        icon_badge = ctk.CTkLabel(header_row, text="\U0001F5FA\uFE0F", font=(dt.FONT_FAMILY, 18),
                                   fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                                   width=38, height=38, corner_radius=dt.RADIUS_SM)
        icon_badge.pack(side="left", padx=(0, 12))
        dt.section_title(header_row, "Live Palani Map", "Department coverage area").pack(side="left")
        live_pill = ctk.CTkLabel(header_row, text="  \u25CF  LIVE  ", font=dt.FONT_SMALL_BOLD,
                                  fg_color=dt.ACCENT_SOFT, text_color=dt.SUCCESS,
                                  corner_radius=dt.RADIUS_PILL)
        live_pill.pack(side="right", pady=2)

        # ---- Map Container Card ------------------------------------------
        c = dt.card(wrap, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER_STRONG)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)

        inner = ctk.CTkFrame(c, fg_color=dt.CARD)
        inner.pack(fill="both", expand=True, padx=16, pady=16)

        if TkinterMapView is not None:
            try:
                map_widget = TkinterMapView(inner, width=560, height=320, corner_radius=dt.RADIUS_SM)
                map_widget.pack(fill="both", expand=True)
                ctk.CTkLabel(inner, text="\u00a9 OpenStreetMap contributors", font=dt.FONT_SMALL,
                             text_color=dt.TEXT_MUTED).pack(anchor="e", padx=6)
                map_widget.set_position(config.PALANI_LATITUDE, config.PALANI_LONGITUDE)
                map_widget.set_zoom(config.PALANI_MAP_DEFAULT_ZOOM)
                map_widget.set_marker(
                    config.PALANI_LATITUDE, config.PALANI_LONGITUDE,
                    text=f"\U0001F4CD {self.officer.department}",
                )
                # ---- Location Information chip ----------------------------
                dept_chip = ctk.CTkLabel(wrap, text=f"  \U0001F4CD  {self.officer.department} coverage area  ",
                                          font=dt.FONT_SMALL_BOLD, fg_color=dt.CARD_ALT,
                                          text_color=dt.TEXT_MUTED, corner_radius=dt.RADIUS_PILL)
                dept_chip.pack(anchor="w", pady=(10, 0))
                return wrap
            except Exception as e:
                print(f"[MAP WARNING] tkintermapview is installed but the map widget failed to load: {e}")
                fallback_reason = f"Map failed to load: {e}"
        else:
            print(f"[MAP WARNING] tkintermapview is not installed: {TKINTERMAPVIEW_IMPORT_ERROR}")
            fallback_reason = "Run: pip install tkintermapview\nfor the interactive zoom/pan map."

        placeholder = dt.card(inner, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        placeholder.pack(fill="both", expand=True)
        ctk.CTkLabel(placeholder, text="\U0001F5FA\uFE0F", font=(dt.FONT_FAMILY, 30),
                     text_color=dt.ACCENT).pack(pady=(48, 6))
        ctk.CTkLabel(
            placeholder,
            text=f"{config.PALANI_CITY_NAME} Map\n"
                 f"({config.PALANI_LATITUDE}, {config.PALANI_LONGITUDE})\n\n{fallback_reason}",
            font=dt.FONT_BODY, text_color=dt.TEXT_MUTED, justify="center",
        ).pack(expand=True, pady=(0, 48))
        return wrap

    # ==================================================================
    # 7) WEATHER & DISASTER PANEL
    # ==================================================================
    def _build_weather_panel(self):
        for w in self.weather_container.winfo_children():
            w.destroy()
        wrap = self.weather_container
        header_row = ctk.CTkFrame(wrap, fg_color="transparent")
        header_row.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(header_row, text="\U0001F326\uFE0F", font=(dt.FONT_FAMILY, 18),
                     fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                     width=38, height=38, corner_radius=dt.RADIUS_SM).pack(side="left", padx=(0, 12))
        dt.section_title(header_row, "Weather & Disaster",
                          f"Live conditions for {config.PALANI_CITY_NAME}").pack(side="left")

        c = dt.card(wrap, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER_STRONG)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)
        self.weather_card = c

        weather_header = ctk.CTkFrame(c, fg_color="transparent")
        weather_header.pack(fill="x", padx=18, pady=(18, 0))
        ctk.CTkLabel(weather_header, text="\U0001F324", font=dt.FONT_ICON_LG, text_color=dt.ACCENT,
                     fg_color=dt.ACCENT_SOFT, corner_radius=22, width=44, height=44).pack(side="left", padx=(0, 12))
        weather_header_col = ctk.CTkFrame(weather_header, fg_color="transparent")
        weather_header_col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(weather_header_col, text="Current Weather", font=dt.FONT_H2,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(weather_header_col, text=config.PALANI_CITY_NAME, font=dt.FONT_SMALL,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(1, 0))

        self.weather_status_frame = ctk.CTkFrame(c, fg_color="transparent")
        self.weather_status_frame.pack(fill="x", padx=18, pady=(12, 0))

        self.weather_metrics_frame = ctk.CTkFrame(c, fg_color="transparent")
        self.weather_metrics_frame.pack(fill="x", padx=18, pady=(8, 4))

        disaster_row = get_db().fetch_one("SELECT * FROM disaster_status WHERE id = 1")
        disaster_status = (disaster_row["status"] if disaster_row else "NORMAL") or "NORMAL"
        info = config.DISASTER_STATUS_LEVELS.get(disaster_status, config.DISASTER_STATUS_LEVELS["NORMAL"])
        status_card = dt.disaster_status_badge(c, f"Disaster Status: {info['label']}", info["color"])
        status_card.pack(fill="x", padx=18, pady=(6, 10))

        btn_row = ctk.CTkFrame(c, fg_color="transparent")
        btn_row.pack(fill="x", padx=18, pady=(0, 16))
        dt.ghost_button(btn_row, "Enable Location", width=150, height=36,
                         command=self._on_enable_location).pack(side="left", padx=(0, 8))
        dt.solid_button(btn_row, "Refresh Weather", width=150, height=36,
                         command=self._on_refresh_weather).pack(side="left")

        self._render_weather()

    def _render_weather(self):
        for w in self.weather_status_frame.winfo_children():
            w.destroy()
        cached = self._get_cached_weather()
        self._render_weather_metrics(cached)
        if self.location_permission_granted:
            self._start_weather_fetch(show_loading_banner=True)
        else:
            ctk.CTkLabel(self.weather_status_frame, text="Showing last cached reading. Enable location for live updates.",
                         font=dt.FONT_SMALL, text_color=dt.TEXT_FAINT, anchor="w").pack(anchor="w")

    def _start_weather_fetch(self, show_loading_banner=False):
        for w in self.weather_status_frame.winfo_children():
            w.destroy()
        if show_loading_banner:
            ctk.CTkLabel(self.weather_status_frame, text="\U0001F504 Fetching latest live weather for Palani...",
                         font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(anchor="w")
        threading.Thread(target=self._fetch_weather_worker, daemon=True).start()

    def _fetch_weather_worker(self):
        # Any failure becomes data=None, which _on_weather_fetched turns into
        # the warning banner (last cached data) - never fake values and never
        # a status stuck on "Fetching...".
        try:
            data = fetch_live_palani_weather()
        except Exception as e:
            print(f"[WEATHER ERROR] Live weather fetch failed: {e}")
            data = None
        # Widgets are only touched on the Tk main thread, via self.after.
        try:
            self.after(0, lambda: self._on_weather_fetched(data))
        except Exception:
            pass  # window was closed while the request was running

    def _on_weather_fetched(self, data):
        if not self.winfo_exists():
            return
        for w in self.weather_status_frame.winfo_children():
            w.destroy()
        if data:
            self._save_weather_cache(data)
            ctk.CTkLabel(self.weather_status_frame, text=f"\u2705 Live weather updated just now.",
                         font=dt.FONT_SMALL, text_color=dt.SUCCESS).pack(anchor="w")
            self._render_weather_metrics(data)
        else:
            ctk.CTkLabel(self.weather_status_frame,
                         text="\u26A0\uFE0F Could not fetch live weather right now. Showing last cached data.",
                         font=dt.FONT_SMALL, text_color=dt.WARNING, wraplength=460, justify="left").pack(anchor="w")

    def _on_enable_location(self):
        granted = request_location_permission(self)
        self.location_permission_granted = granted
        if granted:
            self._start_weather_fetch(show_loading_banner=True)

    def _on_refresh_weather(self):
        self._start_weather_fetch(show_loading_banner=True)

    def _render_weather_metrics(self, data):
        for w in self.weather_metrics_frame.winfo_children():
            w.destroy()
        data = data or {}

        # ---- Hero: current temperature & condition -----------------------
        hero = dt.card(self.weather_metrics_frame, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        hero.pack(fill="x", pady=(0, 12))
        hero_row = ctk.CTkFrame(hero, fg_color="transparent")
        hero_row.pack(fill="x", padx=16, pady=16)
        ctk.CTkLabel(hero_row, text="\U0001F324", font=(dt.FONT_FAMILY, 28), text_color=dt.ACCENT,
                     fg_color=dt.ACCENT_SOFT, corner_radius=30, width=60, height=60).pack(side="left", padx=(0, 16))
        hero_text = ctk.CTkFrame(hero_row, fg_color="transparent")
        hero_text.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(hero_text, text=self._fmt(data.get("temperature_c"), "\u00b0C"),
                     font=(dt.FONT_FAMILY, 34, "bold"), text_color=dt.TEXT, anchor="w").pack(anchor="w")
        condition_text = data.get("condition") or "\u2014"
        feels_like_text = self._fmt(data.get("feels_like_c"), "\u00b0C")
        ctk.CTkLabel(hero_text, text=f"{condition_text}  \u00b7  "
                                      f"Feels like {feels_like_text}",
                     font=dt.FONT_BODY, text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(2, 0))

        # ---- Weather Details: humidity / wind / rain / UV / pressure / -----
        # ---- visibility grid, each a modern icon-badge card ----------------
        metrics = [
            ("\U0001F4A7", "Humidity", self._fmt(data.get("humidity_pct"), "%")),
            ("\U0001F32C", "Wind Speed", self._fmt(data.get("wind_speed_kmh"), " km/h")),
            ("\U0001F327", "Rain Chance", self._fmt(data.get("rain_chance_pct"), "%")),
            ("\U0001F324", "UV Index", self._fmt(data.get("uv_index"), "")),
            ("\U0001F4C8", "Pressure", self._fmt(data.get("pressure_hpa"), " hPa")),
            ("\U0001F441\uFE0F", "Visibility", self._fmt(data.get("visibility_km"), " km")),
        ]
        grid = ctk.CTkFrame(self.weather_metrics_frame, fg_color="transparent")
        grid.pack(fill="x")
        cols = 3
        for i in range(cols):
            grid.grid_columnconfigure(i, weight=1)
        for i, (icon_text, label, value) in enumerate(metrics):
            cell = dt.card(grid, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            cell.grid(row=i // cols, column=i % cols, sticky="nsew", padx=5, pady=5)
            dt.bind_hover(cell, base_border=dt.BORDER, hover_border=dt.GLOW_BORDER)
            ctk.CTkLabel(cell, text=icon_text, font=(dt.FONT_FAMILY, 16), text_color=dt.ACCENT,
                         fg_color=dt.ACCENT_SOFT, corner_radius=15, width=30, height=30).pack(pady=(12, 4))
            ctk.CTkLabel(cell, text=str(value), font=dt.FONT_BODY_BOLD, text_color=dt.TEXT).pack()
            ctk.CTkLabel(cell, text=label, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(pady=(2, 12))

    @staticmethod
    def _fmt(value, suffix=""):
        if value is None:
            return "\u2014"
        try:
            return f"{round(float(value), 1)}{suffix}"
        except (TypeError, ValueError):
            return "\u2014"

    @staticmethod
    def _get_cached_weather():
        row = get_db().fetch_one("SELECT * FROM weather_cache WHERE id = 1")
        return dict(row) if row else None

    @staticmethod
    def _save_weather_cache(data):
        get_db().execute(
            """INSERT INTO weather_cache
                   (id, city, temperature_c, feels_like_c, condition, humidity_pct,
                    wind_speed_kmh, rain_chance_pct, uv_index, pressure_hpa, visibility_km,
                    source, updated_at)
               VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   city=excluded.city, temperature_c=excluded.temperature_c,
                   feels_like_c=excluded.feels_like_c, condition=excluded.condition,
                   humidity_pct=excluded.humidity_pct, wind_speed_kmh=excluded.wind_speed_kmh,
                   rain_chance_pct=excluded.rain_chance_pct, uv_index=excluded.uv_index,
                   pressure_hpa=excluded.pressure_hpa, visibility_km=excluded.visibility_km,
                   source=excluded.source, updated_at=excluded.updated_at""",
            (
                config.PALANI_CITY_NAME, data.get("temperature_c"), data.get("feels_like_c"),
                data.get("condition"), data.get("humidity_pct"), data.get("wind_speed_kmh"),
                data.get("rain_chance_pct"), data.get("uv_index"), data.get("pressure_hpa"),
                data.get("visibility_km"), data.get("source"), data.get("updated_at"),
            ),
        )

    # ==================================================================
    # 12) FOOTER
    # ==================================================================
    def _build_footer(self, parent):
        wrap = dt.card(parent, fg_color=dt.CARD_ALT, border_color=dt.BORDER, radius=dt.RADIUS_SM)
        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=14)
        ctk.CTkLabel(row, text=f"{config.APP_NAME} v{config.APP_VERSION}  \u00b7  Officer Command Center",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(side="left")

        right = ctk.CTkFrame(row, fg_color="transparent")
        right.pack(side="right")
        ctk.CTkButton(
            right, text="About", width=70, height=28, fg_color="transparent",
            hover_color=dt.CARD_HOVER, text_color=dt.TEXT_MUTED, font=dt.FONT_SMALL,
            command=lambda: messagebox.showinfo(
                f"About {config.APP_NAME}",
                f"{config.APP_NAME}\n{config.APP_TAGLINE}\nVersion {config.APP_VERSION}"),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            right, text="Support", width=80, height=28, fg_color="transparent",
            hover_color=dt.CARD_HOVER, text_color=dt.TEXT_MUTED, font=dt.FONT_SMALL,
            command=lambda: messagebox.showinfo(
                "Support", f"Need help? Contact the CivicAI team at {config.ADMIN_EMAIL}"),
        ).pack(side="left")
        return wrap

    # ==================================================================
    # REFRESH ORCHESTRATION
    # ==================================================================
    def _refresh_all_dynamic(self):
        self._refresh_stats()
        self._refresh_notifications()
        self._refresh_table()
        self._refresh_detail()
        self._refresh_emergency()
        self._refresh_citizen_requests()
        self._refresh_analytics()

    # ==================================================================
    # OFFICER ACTIONS (unchanged backend calls)
    # ==================================================================
    def _notify_citizen(self, complaint, new_status):
        try:
            user = User.get_by_id(complaint["user_id"])
            if not user:
                return
            if new_status == "In Progress":
                send_in_progress_email(user.email, user.full_name, complaint["complaint_id"])
            elif new_status == "Completed":
                send_completion_review_email(user.email, user.full_name, complaint["complaint_id"])
            else:
                send_status_update_email(user.email, user.full_name, complaint["complaint_id"], new_status)
        except Exception as e:
            print(f"[NOTIFY NOTICE] Could not notify citizen right now: {e}")

    def _accept(self, complaint_id):
        Complaint.accept(complaint_id, self.officer.officer_id)
        c = Complaint.get_by_id(complaint_id)
        self._notify_citizen(c, "Verified")
        messagebox.showinfo("Accepted", "Complaint accepted and marked as Verified.")
        self._refresh_all_dynamic()

    def _reject(self, complaint_id):
        dialog = ctk.CTkInputDialog(text="Enter reason for rejection:", title="Reject Complaint")
        reason = dialog.get_input()
        if not reason:
            return
        Complaint.reject(complaint_id, self.officer.officer_id, reason)
        c = Complaint.get_by_id(complaint_id)
        self._notify_citizen(c, "Rejected")
        messagebox.showinfo("Rejected", "Complaint has been rejected with the given reason.")
        self._refresh_all_dynamic()

    def _update_status(self, complaint_id):
        new_status = self.status_dropdown.get()
        Complaint.update_status(complaint_id, new_status)
        c = Complaint.get_by_id(complaint_id)
        self._notify_citizen(c, new_status)
        messagebox.showinfo("Status Updated", f"Status updated to: {new_status}")
        self._refresh_all_dynamic()

    def _upload_photo(self, complaint_id, kind):
        path = filedialog.askopenfilename(title=f"Select {kind} photo",
                                           filetypes=[("Image files", "*.jpg *.jpeg *.png"), ("All files", "*.*")])
        if not path:
            return

        dest_dir = config.UPLOAD_SUBDIRS["before_after"]
        filename = f"{complaint_id}_{kind}_{os.path.basename(path)}"
        dest_path = os.path.join(dest_dir, filename)
        try:
            shutil.copy(path, dest_path)
        except Exception as e:
            messagebox.showerror("Error", f"Could not save photo: {e}")
            return

        if kind == "before":
            Complaint.set_before_photo(complaint_id, dest_path)
            messagebox.showinfo("Saved", "Before photo uploaded successfully.")
        else:
            result = Complaint.set_after_photo_and_verify(complaint_id, dest_path)
            messagebox.showinfo("AI Verification Result", result)

        self._refresh_detail()

    def _close(self, complaint_id):
        Complaint.close(complaint_id)
        c = Complaint.get_by_id(complaint_id)
        self._notify_citizen(c, "Completed")
        messagebox.showinfo("Closed", "Complaint marked as Completed.")
        self._refresh_all_dynamic()


# ==========================================================================
# Notification popup (header bell) - premium dark glass, auto-dismiss
# ==========================================================================
class _NotificationPopup(ctk.CTkToplevel):
    def __init__(self, master, anchor_widget, items):
        super().__init__(master)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass
        self.configure(fg_color="transparent")

        card = dt.card(self, radius=dt.RADIUS_SM, fg_color=dt.CARD, border_color=dt.ACCENT, border_width=1)
        card.pack(fill="both", expand=True)
        ctk.CTkLabel(card, text="Notifications", font=dt.FONT_BODY_BOLD, text_color=dt.TEXT,
                     anchor="w").pack(anchor="w", padx=16, pady=(14, 8))
        for icon_text, message, color in items:
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=4)
            ctk.CTkLabel(row, text=icon_text, font=(dt.FONT_FAMILY, 14), text_color=color).pack(
                side="left", padx=(0, 8))
            ctk.CTkLabel(row, text=message, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, anchor="w",
                         wraplength=260, justify="left").pack(side="left", fill="x", expand=True)
        ctk.CTkFrame(card, height=8, fg_color="transparent").pack()

        self.update_idletasks()
        w = 320
        h = max(self.winfo_reqheight(), 90)
        x = anchor_widget.winfo_rootx() + anchor_widget.winfo_width() - w
        y = anchor_widget.winfo_rooty() + anchor_widget.winfo_height() + 8
        self.geometry(f"{w}x{h}+{x}+{y}")
        self._fade_in()
        self.bind("<FocusOut>", lambda _e: self.destroy())
        self.after(6000, self._fade_out)
        try:
            self.focus_force()
        except Exception:
            pass

    def _fade_in(self, alpha=0.0):
        try:
            alpha = min(alpha + 0.18, 1.0)
            self.attributes("-alpha", alpha)
            if alpha < 1.0:
                self.after(12, lambda: self._fade_in(alpha))
        except Exception:
            pass

    def _fade_out(self, alpha=1.0):
        try:
            if not self.winfo_exists():
                return
            alpha = max(alpha - 0.15, 0.0)
            self.attributes("-alpha", alpha)
            if alpha > 0.0:
                self.after(15, lambda: self._fade_out(alpha))
            else:
                self.destroy()
        except Exception:
            try:
                self.destroy()
            except Exception:
                pass
