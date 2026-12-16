"""
admin_dashboard.py
---------------------
Administrative control center - v2 (Premium Admin Command Center redesign)

================================================================================
UI REDESIGN NOTE
================================================================================
This file has been visually redesigned ONLY. Every backend call used by the
previous build is still called exactly the same way, with the exact same
arguments:

    User.list_all / delete
    Officer.create / list_all / delete
    Complaint.list_all / get_by_id / get_statistics / accept / reject /
        update_status
    GovernmentOffice.list_all / add / update / delete
    GovernmentHospital.list_all / add / update / delete
    get_db() raw reads/writes for departments, schemes, government_events,
        disaster_alerts, disaster_status, announcements (same tables, same
        columns, same statements the original admin dashboard already used)

No database schema, AI pipeline, authentication, email service, weather API,
map API, or navigation/login/registration code was touched. The premium
"Dark Blue Glassmorphism" design system used here (colors #07142A / #152238 /
#2563EB / #38BDF8, glass cards, hover glow, fade-ins, animated counters) is
imported unchanged from gui/dashboard_theme.py - the exact same shared theme
module already used by the Citizen Dashboard and the Officer Dashboard - so
the Admin Dashboard now looks like part of the same premium product without
altering that module or either of those two files.

A handful of admin conveniences (search/filter, CSV export, session-only
block/unblock and activate/deactivate flags, a database backup button) are
additive UI-only helpers. None of them touch the database schema; anything
that looks like moderation state (blocked users, deactivated officers,
assigned patrol areas) is intentionally kept in-memory for this session only
and is clearly commented below, so nothing about the existing data model is
changed.
================================================================================
"""

import shutil
import csv
from datetime import datetime
from tkinter import messagebox, filedialog, simpledialog, BooleanVar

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
from models.user import User
from models.officer import Officer
from models.complaint import Complaint
from models.suggestion import Suggestion
from models.office import GovernmentOffice
from models.hospital import GovernmentHospital
from database.db_manager import get_db
from utils.id_generator import generate_generic_id
from utils.email_service import send_officer_welcome_email
from utils.theme_manager import get_saved_mode
from gui.theme_settings_widget import build_theme_settings_card

ACTIVE_STATUSES = ("Verified", "Assigned", "In Progress")

NAV_ITEMS = [
    ("overview", "\U0001F3E0", "Overview"),
    ("users", "\U0001F465", "User Management"),
    ("officers", "\U0001F46E", "Officer Management"),
    ("complaints", "\U0001F4CB", "Complaint Management"),
    ("suggestions", "\U0001F4A1", "Citizen Suggestions"),
    ("analytics", "\U0001F4CA", "Analytics"),
    ("map", "\U0001F5FA", "Map"),
    ("emergency", "\U0001F6A8", "Emergency Control"),
    ("notifications", "\U0001F4E2", "Notifications"),
    ("logs", "\U0001F553", "Activity Logs"),
    ("directory", "\U0001F3E2", "Directory"),
    ("profile", "\U0001F464", "Account Settings"),
    ("settings", "\u2699", "System Settings"),
]


class AdminDashboard(ctk.CTkFrame):
    def __init__(self, master, admin_user, on_logout):
        super().__init__(master, fg_color=dt.BG)
        self.admin_user = admin_user
        self.on_logout = on_logout

        # ---- Session-only UI state (never persisted, no schema changes) --
        self._blocked_user_ids = set()
        self._deactivated_officer_ids = set()
        self._officer_areas = {}
        self._active_nav = "overview"
        self._nav_buttons = {}
        self._notif_popup = None
        self._editing_announcement_id = None
        self.office_editing_id = None
        self.hospital_editing_id = None
        self.scheme_editing_id = None
        self.event_editing_id = None
        self.alert_editing_id = None

        self._build_topbar()
        self._build_body()
        self._build_footer()
        self._show_page("overview")

    # ==================================================================
    # 1) PREMIUM HEADER
    # ==================================================================
    def _build_topbar(self):
        bar = dt.card(self, radius=0, fg_color=dt.CARD, border_width=0, height=76)
        bar.pack(fill="x", side="top")
        bar.pack_propagate(False)

        left = ctk.CTkFrame(bar, fg_color="transparent")
        left.pack(side="left", padx=(22, 10), pady=10)
        ctk.CTkLabel(left, text="\U0001F6E1\uFE0F", font=dt.FONT_ICON_XL,
                     text_color=dt.ACCENT).pack(side="left", padx=(0, 12))
        brand_col = ctk.CTkFrame(left, fg_color="transparent")
        brand_col.pack(side="left")
        ctk.CTkLabel(brand_col, text=f"{config.APP_NAME} Admin", font=dt.FONT_H1,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(brand_col, text="Government Control Center", font=dt.FONT_SMALL,
                     text_color=dt.ACCENT, anchor="w").pack(anchor="w")

        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.pack(side="right", padx=22, pady=10)

        ctk.CTkButton(
            right, text="\u23FB  Logout", command=self.on_logout, width=104, height=40,
            corner_radius=dt.RADIUS_SM, fg_color="transparent", hover_color=dt.CARD_HOVER,
            text_color=dt.DANGER, border_width=1, border_color=dt.DANGER, font=dt.FONT_BUTTON,
        ).pack(side="right", padx=(14, 0))

        id_card = dt.card(right, radius=dt.RADIUS_PILL, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        id_card.pack(side="right", padx=(14, 0))
        id_row = ctk.CTkFrame(id_card, fg_color="transparent")
        id_row.pack(padx=(6, 14), pady=6)
        ctk.CTkLabel(id_row, text="", image=dt.initials_avatar(self._initials()),
                     width=36, height=36).pack(side="left", padx=(0, 10))
        name_col = ctk.CTkFrame(id_row, fg_color="transparent")
        name_col.pack(side="left")
        ctk.CTkLabel(name_col, text=self.admin_user.full_name, font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(name_col, text="Administrator", font=dt.FONT_SMALL,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w")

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

        date_col = ctk.CTkFrame(right, fg_color="transparent")
        date_col.pack(side="right", padx=(0, 14))
        ctk.CTkLabel(date_col, text=datetime.now().strftime("%A, %d %B %Y"),
                     font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, anchor="e").pack(anchor="e")
        ctk.CTkLabel(date_col, text=datetime.now().strftime("%I:%M %p"),
                     font=dt.FONT_BODY_BOLD, text_color=dt.TEXT, anchor="e").pack(anchor="e")

        ctk.CTkFrame(self, height=2, fg_color=dt.ACCENT, corner_radius=0).pack(fill="x", side="top")
        self._update_notif_badge()

    def _initials(self):
        parts = (self.admin_user.full_name or "A").split()
        letters = "".join(p[0] for p in parts[:2] if p)
        return letters.upper() or "A"

    # ==================================================================
    # NOTIFICATIONS BELL POPUP (system-wide summary)
    # ==================================================================
    def _system_notification_items(self):
        stats = Complaint.get_statistics()
        items = []
        critical = sum(
            1 for c in Complaint.list_all()
            if c["status"] in ACTIVE_STATUSES and (c.get("severity") == "Critical" or c.get("priority") == "Urgent")
        )
        if critical:
            items.append((dt.DANGER, f"\U0001F6A8 {critical} critical/urgent complaint(s) need attention."))
        if stats["pending"]:
            items.append((dt.WARNING, f"\u23F3 {stats['pending']} complaint(s) awaiting resolution."))
        today = sum(1 for c in Complaint.list_all() if self._is_today(c.get("created_at")))
        if today:
            items.append((dt.ACCENT, f"\U0001F4C5 {today} new report(s) filed today."))
        if not items:
            items.append((dt.SUCCESS, "\u2705 All clear - nothing urgent right now."))
        return items

    def _update_notif_badge(self):
        try:
            count = sum(1 for _c, txt in self._system_notification_items() if "clear" not in txt)
            self.bell_badge.configure(text=str(count))
        except Exception:
            pass

    def _toggle_notifications_popup(self):
        if self._notif_popup is not None and self._notif_popup.winfo_exists():
            self._notif_popup.destroy()
            self._notif_popup = None
            return
        self._notif_popup = _NotificationPopup(self, self.bell_btn, self._system_notification_items())

    @staticmethod
    def _is_today(created_at):
        if not created_at:
            return False
        try:
            return datetime.fromisoformat(str(created_at)).date() == datetime.now().date()
        except ValueError:
            return str(created_at)[:10] == datetime.now().strftime("%Y-%m-%d")

    # ==================================================================
    # SIDEBAR + CONTENT SHELL
    # ==================================================================
    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color=dt.BG)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        sidebar = dt.card(body, radius=0, fg_color=dt.CARD, border_width=0, width=232)
        sidebar.grid(row=0, column=0, sticky="nsw")
        sidebar.grid_propagate(False)

        nav_scroll = ctk.CTkScrollableFrame(sidebar, fg_color="transparent", width=232)
        nav_scroll.pack(fill="both", expand=True, padx=10, pady=14)

        for key, icon, label in NAV_ITEMS:
            btn = ctk.CTkButton(
                nav_scroll, text=f"  {icon}   {label}", anchor="w", height=44,
                corner_radius=dt.RADIUS_SM, font=dt.FONT_BODY_BOLD,
                fg_color="transparent", hover_color=dt.CARD_HOVER,
                text_color=dt.TEXT_MUTED, command=lambda k=key: self._show_page(k),
            )
            btn.pack(fill="x", pady=3)
            self._nav_buttons[key] = btn

        self.content_outer = ctk.CTkFrame(body, fg_color=dt.BG)
        self.content_outer.grid(row=0, column=1, sticky="nsew")

    def _show_page(self, key):
        self._active_nav = key
        for k, btn in self._nav_buttons.items():
            active = (k == key)
            btn.configure(
                fg_color=dt.PRIMARY_SOFT if active else "transparent",
                text_color=dt.ACCENT if active else dt.TEXT_MUTED,
            )
        for w in self.content_outer.winfo_children():
            w.destroy()
        scroll = ctk.CTkScrollableFrame(self.content_outer, fg_color=dt.BG)
        scroll.pack(fill="both", expand=True, padx=22, pady=20)
        getattr(self, f"_page_{key}")(scroll)

    def _refresh_current_page(self):
        self._show_page(self._active_nav)

    # ==================================================================
    # 2) OVERVIEW PAGE - Welcome card + 3) Statistics cards
    # ==================================================================
    def _page_overview(self, parent):
        self._build_welcome_card(parent).pack(fill="x", pady=(0, 20))

        dt.section_title(parent, "System Overview", "Live snapshot across every module").pack(
            anchor="w", pady=(0, 12))
        stats_wrap = ctk.CTkFrame(parent, fg_color="transparent")
        stats_wrap.pack(fill="x", pady=(0, 24))
        self._render_stat_cards(stats_wrap)

        self._build_quick_actions(parent).pack(fill="x")

    def _build_welcome_card(self, parent):
        c = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
        dt.fade_in(c)
        c.grid_columnconfigure(0, weight=1)

        left = ctk.CTkFrame(c, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=28, pady=24)
        hour = datetime.now().hour
        greeting = "Good Morning" if hour < 12 else ("Good Afternoon" if hour < 17 else "Good Evening")
        ctk.CTkLabel(left, text=f"{greeting}, Welcome Administrator", font=dt.FONT_SMALL,
                     text_color=dt.ACCENT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(left, text=self.admin_user.full_name, font=dt.FONT_DISPLAY,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w", pady=(2, 6))
        ctk.CTkLabel(left, text="Today's Overview \u00b7 Full administrative control of CivicAI",
                     font=dt.FONT_BODY, text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w")

        right = ctk.CTkFrame(c, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e", padx=28, pady=24)
        ctk.CTkLabel(right, text=datetime.now().strftime("%A"), font=dt.FONT_H1,
                     text_color=dt.ACCENT, anchor="e").pack(anchor="e")
        ctk.CTkLabel(right, text=datetime.now().strftime("%d %B %Y"), font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT, anchor="e").pack(anchor="e", pady=(2, 0))
        return c

    def _render_stat_cards(self, wrap):
        for w in wrap.winfo_children():
            w.destroy()
        for col in range(4):
            wrap.grid_columnconfigure(col, weight=1)

        stats = Complaint.get_statistics()
        complaints = Complaint.list_all()
        today_count = sum(1 for c in complaints if self._is_today(c.get("created_at")))
        emergency_count = sum(
            1 for c in complaints
            if c["status"] in ACTIVE_STATUSES and (c.get("severity") == "Critical" or c.get("priority") == "Urgent")
        )

        cards = [
            ("\U0001F468\u200D\U0001F469\u200D\U0001F467", "Total Citizens", len(User.list_all()), dt.ACCENT),
            ("\U0001F46E", "Total Officers", len(Officer.list_all()), dt.PRIMARY),
            ("\U0001F4CB", "Total Complaints", stats["total"], dt.INFO),
            ("\u23F3", "Pending Complaints", stats["pending"], dt.WARNING),
            ("\u2705", "Resolved Complaints", stats["completed"], dt.SUCCESS),
            ("\U0001F6A8", "Emergency Reports", emergency_count, dt.DANGER),
            ("\U0001F4C5", "Today's Reports", today_count, "#A78BFA"),
            ("\U0001F7E2", "System Status", "Online", dt.SUCCESS),
        ]
        for i, (icon_text, label, value, color) in enumerate(cards):
            card = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
            card.grid(row=i // 4, column=i % 4, sticky="nsew", padx=6, pady=6)
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=color)
            dt.fade_in(card)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=16, pady=(16, 0))
            ctk.CTkLabel(top, text=icon_text, font=dt.FONT_ICON_LG, text_color=color).pack(side="left")
            ctk.CTkLabel(top, text="\u25CF", font=(dt.FONT_FAMILY, 10), text_color=color).pack(side="right")

            if isinstance(value, int):
                num_lbl = ctk.CTkLabel(card, text="0", font=dt.FONT_STAT, text_color=dt.TEXT, anchor="w")
                num_lbl.pack(anchor="w", padx=16, pady=(6, 0))
                dt.animate_count(num_lbl, value)
            else:
                ctk.CTkLabel(card, text=str(value), font=dt.FONT_STAT, text_color=color,
                             anchor="w").pack(anchor="w", padx=16, pady=(6, 0))

            ctk.CTkLabel(card, text=label, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         anchor="w").pack(anchor="w", padx=16, pady=(0, 16))

    def _build_quick_actions(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        dt.section_title(wrap, "Quick Actions", "Jump straight to what needs attention").pack(
            anchor="w", pady=(0, 12))

        grid = ctk.CTkFrame(wrap, fg_color="transparent")
        grid.pack(fill="x")
        for c in range(4):
            grid.grid_columnconfigure(c, weight=1)

        actions = [
            ("\U0001F504", "Refresh Dashboard", "Reload every panel", self._refresh_current_page),
            ("\U0001F465", "Manage Users", "View and moderate citizens", lambda: self._show_page("users")),
            ("\U0001F6A8", "Emergency Control", "Handle critical cases", lambda: self._show_page("emergency")),
            ("\U0001F4E2", "Broadcast", "Publish an announcement", lambda: self._show_page("notifications")),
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

    # ==================================================================
    # 4) USER MANAGEMENT
    # ==================================================================
    def _page_users(self, parent):
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", pady=(0, 12))
        dt.section_title(header, "Registered Citizens", "Search, moderate and export citizen accounts").pack(
            side="left")

        tools = ctk.CTkFrame(header, fg_color="transparent")
        tools.pack(side="right")
        dt.ghost_button(tools, "Export CSV", width=120, height=36, command=self._export_users_csv).pack(
            side="left", padx=(0, 8))
        dt.ghost_button(tools, "Refresh", width=100, height=36, command=self._refresh_current_page).pack(
            side="left")

        filter_row = ctk.CTkFrame(parent, fg_color="transparent")
        filter_row.pack(fill="x", pady=(0, 14))
        self.user_search_entry = ctk.CTkEntry(
            filter_row, placeholder_text="Search by name, ID or email...", width=340,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.user_search_entry.pack(side="left", padx=(0, 8))
        dt.solid_button(filter_row, "Search", width=110, height=36,
                         command=self._refresh_users_list).pack(side="left", padx=(0, 8))
        self.user_district_filter = dt.combo_box(
            filter_row, values=["All Districts"] + sorted({u.district for u in User.list_all() if u.district}),
            width=200, fg_color=dt.CARD_ALT, border_color=dt.BORDER, button_color=dt.PRIMARY,
            button_hover_color=dt.PRIMARY_DARK, text_color=dt.TEXT, dropdown_fg_color=dt.CARD,
            command=lambda _v: self._refresh_users_list())
        self.user_district_filter.set("All Districts")
        self.user_district_filter.pack(side="left")

        self.users_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.users_list_frame.pack(fill="both", expand=True)
        self._refresh_users_list()

    def _refresh_users_list(self):
        for w in self.users_list_frame.winfo_children():
            w.destroy()

        query = self.user_search_entry.get().strip().lower() if hasattr(self, "user_search_entry") else ""
        district = self.user_district_filter.get() if hasattr(self, "user_district_filter") else "All Districts"

        users = User.list_all()
        if query:
            users = [u for u in users if query in u.full_name.lower() or query in u.user_id.lower()
                     or query in u.email.lower()]
        if district and district != "All Districts":
            users = [u for u in users if u.district == district]

        if not users:
            empty = dt.card(self.users_list_frame, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            empty.pack(fill="x", pady=4)
            ctk.CTkLabel(empty, text="No citizens match this search.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(padx=14, pady=18)
            return

        for u in users:
            blocked = u.user_id in self._blocked_user_ids
            row = dt.card(self.users_list_frame, fg_color=dt.CARD,
                          border_color=dt.DANGER if blocked else dt.BORDER)
            row.pack(fill="x", pady=4)
            dt.bind_hover(row, base_border=dt.DANGER if blocked else dt.BORDER, hover_border=dt.ACCENT)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=16, pady=10)
            name_row = ctk.CTkFrame(info, fg_color="transparent")
            name_row.pack(anchor="w")
            ctk.CTkLabel(name_row, text=f"{u.full_name}  ({u.user_id})", font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT).pack(side="left")
            if blocked:
                dt.pill(name_row, "BLOCKED", bg=dt.DANGER).pack(side="left", padx=(8, 0))
            ctk.CTkLabel(info, text=f"{u.email}  \u00b7  {u.district}, {u.taluk}", font=dt.FONT_SMALL,
                         text_color=dt.TEXT_MUTED).pack(anchor="w", pady=(2, 0))

            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(side="right", padx=14)
            dt.ghost_button(actions, "View", width=64, height=30,
                            command=lambda u=u: self._view_user(u)).pack(side="left", padx=3)
            dt.ghost_button(actions, "Edit", width=64, height=30,
                            command=lambda u=u: self._edit_user(u)).pack(side="left", padx=3)
            if blocked:
                dt.ghost_button(actions, "Unblock", width=76, height=30, text_color=dt.SUCCESS,
                                border_color=dt.SUCCESS,
                                command=lambda u=u: self._toggle_block_user(u)).pack(side="left", padx=3)
            else:
                dt.ghost_button(actions, "Block", width=64, height=30, text_color=dt.WARNING,
                                border_color=dt.WARNING,
                                command=lambda u=u: self._toggle_block_user(u)).pack(side="left", padx=3)
            ctk.CTkButton(actions, text="Delete", width=70, height=30, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_BUTTON,
                          command=lambda uid=u.user_id: self._delete_user(uid)).pack(side="left", padx=3)

    def _view_user(self, u):
        messagebox.showinfo(
            "Citizen Details",
            f"Name: {u.full_name}\nID: {u.user_id}\nEmail: {u.email}\nMobile: {u.mobile}\n"
            f"WhatsApp: {u.whatsapp}\nLocation: {u.village_city}, {u.taluk}, {u.district}\nRole: {u.role}",
        )

    def _edit_user(self, u):
        new_mobile = simpledialog.askstring(
            "Edit Citizen (display only)",
            f"Editable citizen fields are limited to what the current data model exposes.\n"
            f"Contact number on file for {u.full_name}:",
            initialvalue=u.mobile, parent=self,
        )
        if new_mobile is not None:
            messagebox.showinfo(
                "Note",
                "Citizen record fields are managed through registration/profile data. "
                "This preview does not persist changes without a database update endpoint.")

    def _toggle_block_user(self, u):
        if u.user_id in self._blocked_user_ids:
            self._blocked_user_ids.discard(u.user_id)
            messagebox.showinfo("Unblocked", f"{u.full_name} has been unblocked for this session.")
        else:
            if messagebox.askyesno("Confirm Block", f"Block {u.full_name} for this session?"):
                self._blocked_user_ids.add(u.user_id)
            else:
                return
        self._refresh_users_list()

    def _delete_user(self, user_id):
        if not messagebox.askyesno(
                "Confirm",
                f"Delete user {user_id}? This cannot be undone.\n\n"
                "Their complaints and suggestions are kept for audit records "
                "(shown as 'Deleted Citizen')."):
            return
        try:
            result = User.delete(user_id)
        except ValueError as e:
            messagebox.showerror("Cannot Delete User", str(e))
            return
        except Exception as e:  # never let an unexpected error crash the UI
            messagebox.showerror("Delete Failed",
                                 f"Something went wrong while deleting this user.\n\n{e}")
            return
        self._blocked_user_ids.discard(user_id)
        self._refresh_users_list()
        messagebox.showinfo(
            "User Deleted",
            f"User {user_id} was deleted.\n"
            f"{result['complaints_kept']} complaint(s) and "
            f"{result['suggestions_kept']} suggestion(s) were retained for audit.")

    def _export_users_csv(self):
        users = User.list_all()
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV file", "*.csv")],
            initialfile="civicai_citizens_export.csv", title="Export Citizens")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["User ID", "Full Name", "Email", "Mobile", "District", "Taluk", "Village/City"])
                for u in users:
                    writer.writerow([u.user_id, u.full_name, u.email, u.mobile, u.district, u.taluk, u.village_city])
            messagebox.showinfo("Exported", f"Citizen list exported to:\n{path}")
        except OSError as e:
            messagebox.showerror("Export Failed", str(e))

    # ==================================================================
    # 5) OFFICER MANAGEMENT
    # ==================================================================
    def _page_officers(self, parent):
        dt.section_title(parent, "Create New Officer Account", "Onboard a department officer").pack(
            anchor="w", pady=(0, 12))
        form_card = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
        form_card.pack(fill="x", pady=(0, 22))

        grid = ctk.CTkFrame(form_card, fg_color="transparent")
        grid.pack(fill="x", padx=18, pady=18)
        self.officer_name_entry = ctk.CTkEntry(grid, placeholder_text="Full Name", width=280,
                                                fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.officer_name_entry.grid(row=0, column=0, padx=(0, 10), pady=6, sticky="w")
        self.officer_email_entry = ctk.CTkEntry(grid, placeholder_text="Email", width=280,
                                                 fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.officer_email_entry.grid(row=0, column=1, pady=6, sticky="w")

        self.officer_mobile_entry = ctk.CTkEntry(grid, placeholder_text="Mobile Number", width=280,
                                                  fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.officer_mobile_entry.grid(row=1, column=0, padx=(0, 10), pady=6, sticky="w")

        dept_names = [d["name"] for d in get_db().fetch_all("SELECT name FROM departments")]
        self.officer_dept_dropdown = dt.combo_box(
            grid, values=dept_names or ["General Administration Office"], width=280,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, button_color=dt.PRIMARY,
            button_hover_color=dt.PRIMARY_DARK, text_color=dt.TEXT, dropdown_fg_color=dt.CARD)
        if dept_names:
            self.officer_dept_dropdown.set(dept_names[0])
        self.officer_dept_dropdown.grid(row=1, column=1, pady=6, sticky="w")

        self.officer_password_entry = ctk.CTkEntry(grid, placeholder_text="Temporary Password", width=280,
                                                    show="*", fg_color=dt.CARD_ALT, border_color=dt.BORDER,
                                                    text_color=dt.TEXT)
        self.officer_password_entry.grid(row=2, column=0, padx=(0, 10), pady=6, sticky="w")

        dt.solid_button(form_card, "Create Officer", width=180, height=42,
                         command=self._create_officer).pack(padx=18, pady=(0, 18), anchor="w")

        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", pady=(0, 12))
        dt.section_title(header, "Existing Officers", "Assign areas, review performance and manage status").pack(
            side="left")
        self.officer_search_entry = ctk.CTkEntry(
            header, placeholder_text="Search officers...", width=220,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.officer_search_entry.pack(side="right")
        self.officer_search_entry.bind("<KeyRelease>", lambda _e: self._refresh_officers_list())

        self.officers_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.officers_list_frame.pack(fill="both", expand=True)
        self._refresh_officers_list()

    def _create_officer(self):
        name = self.officer_name_entry.get().strip()
        email = self.officer_email_entry.get().strip()
        mobile = self.officer_mobile_entry.get().strip()
        department = self.officer_dept_dropdown.get()
        password = self.officer_password_entry.get().strip()

        if not all([name, email, mobile, department, password]):
            messagebox.showwarning("Missing Details", "Please fill in all officer details.")
            return
        try:
            officer = Officer.create(name, email, mobile, department, password)
        except ValueError as e:
            messagebox.showerror("Error", str(e))
            return

        # Automatically email the officer their credentials. This never
        # rolls back the account that was just created above - a failed
        # send only changes the confirmation message shown below.
        try:
            email_sent = send_officer_welcome_email(
                to_email=officer.email,
                full_name=officer.full_name,
                officer_id=officer.officer_id,
                username=officer.officer_id,
                temp_password=password,
                department=officer.department,
            )
        except Exception:
            email_sent = False

        if email_sent:
            messagebox.showinfo(
                "Officer Created",
                f"Officer ID: {officer.officer_id}\n\n"
                f"Login credentials have been emailed to {officer.email}.",
            )
        else:
            messagebox.showwarning(
                "Officer Created",
                f"Officer account created successfully, but email could not be delivered.\n\n"
                f"Officer ID: {officer.officer_id}\n"
                f"Please share these credentials with the officer manually.",
            )

        for entry in (self.officer_name_entry, self.officer_email_entry, self.officer_mobile_entry,
                      self.officer_password_entry):
            entry.delete(0, "end")
        self._refresh_officers_list()

    def _officer_performance(self, officer):
        complaints = [c for c in Complaint.list_all() if c.get("officer_id") == officer.officer_id]
        total = len(complaints)
        completed = sum(1 for c in complaints if c["status"] == "Completed")
        rate = (completed / total * 100) if total else 0
        return total, completed, rate

    def _refresh_officers_list(self):
        for w in self.officers_list_frame.winfo_children():
            w.destroy()

        query = self.officer_search_entry.get().strip().lower() if hasattr(self, "officer_search_entry") else ""
        officers = Officer.list_all()
        if query:
            officers = [o for o in officers if query in o.full_name.lower() or query in o.officer_id.lower()
                        or query in o.department.lower()]

        if not officers:
            empty = dt.card(self.officers_list_frame, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            empty.pack(fill="x", pady=4)
            ctk.CTkLabel(empty, text="No officers found.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(padx=14, pady=18)
            return

        for o in officers:
            deactivated = o.officer_id in self._deactivated_officer_ids
            total, completed, rate = self._officer_performance(o)
            area = self._officer_areas.get(o.officer_id, "Unassigned")

            row = dt.card(self.officers_list_frame, fg_color=dt.CARD,
                          border_color=dt.TEXT_FAINT if deactivated else dt.BORDER)
            row.pack(fill="x", pady=4)
            dt.bind_hover(row, base_border=dt.TEXT_FAINT if deactivated else dt.BORDER, hover_border=dt.ACCENT)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=16, pady=10)
            name_row = ctk.CTkFrame(info, fg_color="transparent")
            name_row.pack(anchor="w")
            ctk.CTkLabel(name_row, text=f"{o.full_name}  ({o.officer_id})", font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT).pack(side="left")
            dt.pill(name_row, "INACTIVE" if deactivated else "ACTIVE",
                    bg=dt.TEXT_FAINT if deactivated else dt.SUCCESS).pack(side="left", padx=(8, 0))
            ctk.CTkLabel(info, text=f"{o.department}  \u00b7  {o.email}  \u00b7  Area: {area}",
                         font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(anchor="w", pady=(2, 0))
            ctk.CTkLabel(info, text=f"Performance: {completed}/{total} resolved ({rate:.0f}%)",
                         font=dt.FONT_SMALL, text_color=dt.ACCENT).pack(anchor="w", pady=(2, 0))

            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(side="right", padx=14)
            dt.ghost_button(actions, "Assign Area", width=94, height=30,
                            command=lambda o=o: self._assign_officer_area(o)).pack(side="left", padx=3)
            if deactivated:
                dt.ghost_button(actions, "Activate", width=76, height=30, text_color=dt.SUCCESS,
                                border_color=dt.SUCCESS,
                                command=lambda o=o: self._toggle_officer_active(o)).pack(side="left", padx=3)
            else:
                dt.ghost_button(actions, "Deactivate", width=86, height=30, text_color=dt.WARNING,
                                border_color=dt.WARNING,
                                command=lambda o=o: self._toggle_officer_active(o)).pack(side="left", padx=3)
            ctk.CTkButton(actions, text="Delete", width=70, height=30, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_BUTTON,
                          command=lambda oid=o.officer_id: self._delete_officer(oid)).pack(side="left", padx=3)

    def _assign_officer_area(self, officer):
        area = simpledialog.askstring(
            "Assign Patrol Area", f"Enter the area/beat to assign to {officer.full_name}:",
            initialvalue=self._officer_areas.get(officer.officer_id, ""), parent=self)
        if area is not None:
            self._officer_areas[officer.officer_id] = area.strip() or "Unassigned"
            self._refresh_officers_list()

    def _toggle_officer_active(self, officer):
        if officer.officer_id in self._deactivated_officer_ids:
            self._deactivated_officer_ids.discard(officer.officer_id)
        else:
            self._deactivated_officer_ids.add(officer.officer_id)
        self._refresh_officers_list()

    def _delete_officer(self, officer_id):
        if messagebox.askyesno("Confirm", f"Delete officer {officer_id}?"):
            Officer.delete(officer_id)
            self._deactivated_officer_ids.discard(officer_id)
            self._officer_areas.pop(officer_id, None)
            self._refresh_officers_list()

    # ==================================================================
    # 6) COMPLAINT MANAGEMENT
    # ==================================================================
    def _page_complaints(self, parent):
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", pady=(0, 14))
        dt.section_title(header, "All Complaints", "Assign officers, track priority and manage status").pack(
            side="left")

        filt = ctk.CTkFrame(header, fg_color="transparent")
        filt.pack(side="right")
        self.complaint_status_filter = dt.combo_box(
            filt, values=["All"] + config.COMPLAINT_STATUSES + ["Rejected"], width=170,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, button_color=dt.PRIMARY,
            button_hover_color=dt.PRIMARY_DARK, text_color=dt.TEXT, dropdown_fg_color=dt.CARD,
            command=lambda _v: self._refresh_complaints_list())
        self.complaint_status_filter.set("All")
        self.complaint_status_filter.pack(side="left", padx=(0, 8))
        dt.ghost_button(filt, "Refresh", width=100, height=36,
                         command=self._refresh_complaints_list).pack(side="left")

        self.complaints_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.complaints_list_frame.pack(fill="both", expand=True)
        self._refresh_complaints_list()

    def _refresh_complaints_list(self):
        for w in self.complaints_list_frame.winfo_children():
            w.destroy()

        status = self.complaint_status_filter.get()
        status_filter = None if status == "All" else status
        complaints = Complaint.list_all(status_filter=status_filter)

        if not complaints:
            empty = dt.card(self.complaints_list_frame, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            empty.pack(fill="x", pady=4)
            ctk.CTkLabel(empty, text="No complaints found for this filter.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(padx=14, pady=18)
            return

        for c in complaints:
            card = dt.card(self.complaints_list_frame, fg_color=dt.CARD, border_color=dt.BORDER)
            card.pack(fill="x", pady=6)
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.status_color(c["status"]))

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=16, pady=(12, 2))
            ctk.CTkLabel(top, text=c["ai_title"] or c["category"], font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT).pack(side="left")
            dt.pill(top, c["status"], bg=dt.status_color(c["status"])).pack(side="right")

            ctk.CTkLabel(
                card, text=f"ID: {c['complaint_id']}  \u00b7  {c['category']}  \u00b7  {c['department']}  \u00b7  "
                           f"Priority: {c.get('priority') or '—'}  \u00b7  Filed: {c['created_at']}",
                font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, wraplength=900, justify="left",
            ).pack(anchor="w", padx=16, pady=(0, 10))

            actions = ctk.CTkFrame(card, fg_color="transparent")
            actions.pack(fill="x", padx=16, pady=(0, 14))
            dt.ghost_button(actions, "View", width=80, height=32,
                            command=lambda c=c: self._view_complaint(c)).pack(side="left", padx=(0, 6))
            dt.ghost_button(actions, "Assign Officer", width=120, height=32,
                            command=lambda c=c: self._assign_complaint_officer(c)).pack(side="left", padx=(0, 6))
            ctk.CTkButton(actions, text="Delete", width=80, height=32, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_BUTTON,
                          command=lambda cid=c["complaint_id"]: self._delete_complaint(cid)).pack(side="left")

    def _view_complaint(self, c):
        address_text = c.get("full_address") or "Not provided"
        if c.get("landmark"):
            address_text += f" (Landmark: {c['landmark']})"
        if c.get("pincode"):
            address_text += f" - {c['pincode']}"
        messagebox.showinfo(
            "Complaint Details",
            f"ID: {c['complaint_id']}\nCategory: {c['category']}\nDepartment: {c['department']}\n"
            f"Status: {c['status']}\nSeverity: {c.get('severity')}\nPriority: {c.get('priority')}\n"
            f"Officer Assigned: {c.get('officer_id') or 'Unassigned'}\nAddress: {address_text}\n\n"
            f"Description: {c.get('description') or '—'}",
        )

    def _assign_complaint_officer(self, c):
        candidates = [o for o in Officer.list_all() if o.department == c["department"]]
        if not candidates:
            messagebox.showwarning("No Officers", f"No officers found in {c['department']}.")
            return
        names = [f"{o.full_name} ({o.officer_id})" for o in candidates]
        choice = simpledialog.askstring(
            "Assign Officer",
            "Enter the exact Officer ID to assign:\n\n" + "\n".join(names),
            parent=self,
        )
        if not choice:
            return
        match = next((o for o in candidates if o.officer_id == choice.strip()), None)
        if not match:
            messagebox.showerror("Not Found", "No matching officer ID in this department.")
            return
        Complaint.accept(c["complaint_id"], match.officer_id)
        messagebox.showinfo("Assigned", f"Complaint assigned to {match.full_name}.")
        self._refresh_complaints_list()

    def _delete_complaint(self, complaint_id):
        if messagebox.askyesno("Confirm Delete", "Permanently delete this complaint record?"):
            get_db().execute("DELETE FROM complaints WHERE complaint_id = ?", (complaint_id,))
            self._refresh_complaints_list()

    # ==================================================================
    # 6B) CITIZEN SUGGESTIONS
    # ==================================================================
    def _page_suggestions(self, parent):
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", pady=(0, 14))
        dt.section_title(header, "Citizen Suggestions", "Every suggestion submitted by citizens").pack(
            side="left")
        dt.ghost_button(header, "Refresh", width=100, height=36,
                         command=self._refresh_suggestions_list).pack(side="right")

        self.suggestions_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.suggestions_list_frame.pack(fill="both", expand=True)
        self._refresh_suggestions_list()

    def _refresh_suggestions_list(self):
        for w in self.suggestions_list_frame.winfo_children():
            w.destroy()

        suggestions = Suggestion.list_all()

        if not suggestions:
            empty = dt.card(self.suggestions_list_frame, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            empty.pack(fill="x", pady=4)
            ctk.CTkLabel(empty, text="No citizen suggestions yet.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(padx=14, pady=18)
            return

        for s in suggestions:
            citizen = User.get_by_id(s["user_id"])
            citizen_name = citizen.full_name if citizen else "Unknown Citizen"

            card = dt.card(self.suggestions_list_frame, fg_color=dt.CARD, border_color=dt.BORDER)
            card.pack(fill="x", pady=6)
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=16, pady=(12, 2))
            ctk.CTkLabel(top, text=f"{citizen_name}  ({s['user_id']})", font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT).pack(side="left")
            dt.pill(top, s["suggestion_type"], bg=dt.PRIMARY).pack(side="right")

            ctk.CTkLabel(
                card, text=s.get("description") or "—", font=dt.FONT_BODY, text_color=dt.TEXT_MUTED,
                wraplength=900, justify="left",
            ).pack(anchor="w", padx=16, pady=(2, 4))

            ctk.CTkLabel(
                card, text=f"Location: {s.get('location') or '—'}  \u00b7  Date & Time: {s['created_at']}",
                font=dt.FONT_SMALL, text_color=dt.TEXT_FAINT,
            ).pack(anchor="w", padx=16, pady=(0, 10))

            actions = ctk.CTkFrame(card, fg_color="transparent")
            actions.pack(fill="x", padx=16, pady=(0, 14))
            dt.ghost_button(actions, "View", width=80, height=32,
                            command=lambda s=s, n=citizen_name: self._view_suggestion(s, n)).pack(
                side="left", padx=(0, 6))
            ctk.CTkButton(actions, text="Delete", width=80, height=32, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_BUTTON,
                          command=lambda sid=s["suggestion_id"]: self._delete_suggestion(sid)).pack(side="left")

    def _view_suggestion(self, s, citizen_name):
        messagebox.showinfo(
            "Suggestion Details",
            f"Citizen Name: {citizen_name}\nCitizen ID: {s['user_id']}\n"
            f"Category: {s['suggestion_type']}\nLocation: {s.get('location') or '—'}\n"
            f"Date & Time: {s['created_at']}\nStatus: {s.get('status') or '—'}\n\n"
            f"Suggestion: {s.get('description') or '—'}",
        )

    def _delete_suggestion(self, suggestion_id):
        if messagebox.askyesno("Confirm Delete", "Permanently delete this suggestion record?"):
            Suggestion.delete(suggestion_id)
            self._refresh_suggestions_list()

    # ==================================================================
    # 7) ANALYTICS
    # ==================================================================
    def _page_analytics(self, parent):
        dt.section_title(parent, "Analytics", "Complaint trends, resolution rate and department performance").pack(
            anchor="w", pady=(0, 14))

        stats = Complaint.get_statistics()
        summary = ctk.CTkFrame(parent, fg_color="transparent")
        summary.pack(fill="x", pady=(0, 20))
        for i in range(3):
            summary.grid_columnconfigure(i, weight=1)
        resolution_rate = (stats["completed"] / stats["total"] * 100) if stats["total"] else 0
        for i, (label, value, color) in enumerate([
            ("Total Complaints", stats["total"], dt.ACCENT),
            ("Pending", stats["pending"], dt.WARNING),
            ("Resolution Rate", f"{resolution_rate:.0f}%", dt.SUCCESS),
        ]):
            c = dt.card(summary, fg_color=dt.CARD, border_color=dt.BORDER, height=100)
            c.grid(row=0, column=i, sticky="nsew", padx=6)
            c.grid_propagate(False)
            ctk.CTkLabel(c, text=str(value), font=dt.FONT_STAT, text_color=color).pack(pady=(18, 0))
            ctk.CTkLabel(c, text=label, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack()

        dt.section_title(parent, "Department Performance", "Completion rate per department").pack(
            anchor="w", pady=(4, 10))
        for d in stats["by_department"]:
            rate = (d["completed"] / d["total"] * 100) if d["total"] else 0
            row = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=4)
            ctk.CTkLabel(row, text=d["department"], font=dt.FONT_BODY, text_color=dt.TEXT).pack(
                side="left", padx=16, pady=12)
            bar_wrap = ctk.CTkFrame(row, fg_color=dt.CARD_ALT, height=10, corner_radius=5)
            bar_wrap.pack(side="left", fill="x", expand=True, padx=12)
            bar = ctk.CTkProgressBar(bar_wrap, height=10, progress_color=dt.SUCCESS, fg_color=dt.CARD_ALT)
            bar.pack(fill="x")
            dt.animate_progress(bar, rate / 100)
            ctk.CTkLabel(row, text=f"{d['completed']}/{d['total']} ({rate:.0f}%)", font=dt.FONT_SMALL,
                         text_color=dt.TEXT_MUTED).pack(side="right", padx=16)

        dt.section_title(parent, "Complaint Trend by Category", "Volume of complaints filed per category").pack(
            anchor="w", pady=(20, 10))
        max_total = max((cdata["total"] for cdata in stats["by_category"]), default=1) or 1
        for cdata in stats["by_category"]:
            row = ctk.CTkFrame(parent, fg_color="transparent")
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=cdata["category"], font=dt.FONT_SMALL, text_color=dt.TEXT,
                         width=220, anchor="w").pack(side="left")
            bar_wrap = ctk.CTkFrame(row, fg_color=dt.CARD_ALT, height=14, corner_radius=7)
            bar_wrap.pack(side="left", fill="x", expand=True, padx=8)
            bar = ctk.CTkProgressBar(bar_wrap, height=14, progress_color=dt.ACCENT, fg_color=dt.CARD_ALT)
            bar.pack(fill="x")
            dt.animate_progress(bar, cdata["total"] / max_total)
            ctk.CTkLabel(row, text=str(cdata["total"]), font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         width=30).pack(side="left")

        dt.section_title(parent, "Area-Wise Reports", "Complaints grouped by citizen district").pack(
            anchor="w", pady=(20, 10))
        area_rows = get_db().fetch_all(
            """SELECT u.district AS district, COUNT(*) AS total
               FROM complaints c JOIN users u ON c.user_id = u.user_id
               WHERE u.district IS NOT NULL AND u.district != ''
               GROUP BY u.district ORDER BY total DESC""")
        if not area_rows:
            ctk.CTkLabel(parent, text="No area data available yet.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(anchor="w", pady=6)
        for r in area_rows:
            row = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=r["district"], font=dt.FONT_BODY, text_color=dt.TEXT).pack(
                side="left", padx=16, pady=10)
            ctk.CTkLabel(row, text=f"{r['total']} report(s)", font=dt.FONT_SMALL,
                         text_color=dt.TEXT_MUTED).pack(side="right", padx=16)

        dt.section_title(parent, "Monthly Reports", "Complaints filed per calendar month").pack(
            anchor="w", pady=(20, 10))
        month_rows = get_db().fetch_all(
            """SELECT strftime('%Y-%m', created_at) AS ym, COUNT(*) AS total
               FROM complaints GROUP BY ym ORDER BY ym DESC LIMIT 12""")
        if not month_rows:
            ctk.CTkLabel(parent, text="No monthly data available yet.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(anchor="w", pady=6)
        for r in month_rows:
            row = ctk.CTkFrame(parent, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=r["ym"] or "Unknown", font=dt.FONT_SMALL, text_color=dt.TEXT,
                         width=100, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=str(r["total"]), font=dt.FONT_SMALL, text_color=dt.ACCENT).pack(side="left")

    # ==================================================================
    # 8) MAP SECTION
    # ==================================================================
    def _page_map(self, parent):
        # ---- Header / Title Card -------------------------------------
        header = dt.card(parent, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        header.pack(fill="x", pady=(0, 16))
        header_row = ctk.CTkFrame(header, fg_color="transparent")
        header_row.pack(fill="x", padx=18, pady=14)
        icon_badge = ctk.CTkLabel(header_row, text="\U0001F5FA\uFE0F", font=(dt.FONT_FAMILY, 20),
                                   fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                                   width=44, height=44, corner_radius=dt.RADIUS_SM)
        icon_badge.pack(side="left", padx=(0, 14))
        title_col = ctk.CTkFrame(header_row, fg_color="transparent")
        title_col.pack(side="left", fill="x", expand=True)
        dt.section_title(title_col, "Live Situational Map",
                          "Complaint locations, offices, hospitals and officers").pack(anchor="w")
        live_pill = ctk.CTkLabel(header_row, text="  \u25CF  LIVE  ", font=dt.FONT_SMALL_BOLD,
                                  fg_color=dt.ACCENT_SOFT, text_color=dt.SUCCESS,
                                  corner_radius=dt.RADIUS_PILL)
        live_pill.pack(side="right", pady=2)

        # ---- Map Container Card ---------------------------------------
        c = dt.card(parent, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER_STRONG)
        c.pack(fill="both", expand=True)
        inner = ctk.CTkFrame(c, fg_color=dt.CARD)
        inner.pack(fill="both", expand=True, padx=16, pady=16)

        if TkinterMapView is not None:
            try:
                map_widget = TkinterMapView(inner, width=900, height=440, corner_radius=dt.RADIUS)
                map_widget.pack(fill="both", expand=True)
                ctk.CTkLabel(inner, text="\u00a9 OpenStreetMap contributors", font=dt.FONT_SMALL,
                             text_color=dt.TEXT_MUTED).pack(anchor="e", padx=6)
                map_widget.set_position(config.PALANI_LATITUDE, config.PALANI_LONGITUDE)
                map_widget.set_zoom(config.PALANI_MAP_DEFAULT_ZOOM)

                for c_row in Complaint.list_all():
                    if c_row.get("latitude") and c_row.get("longitude"):
                        color = "red" if c_row.get("severity") == "Critical" else (
                            "orange" if c_row.get("severity") == "High" else "yellow")
                        map_widget.set_marker(
                            c_row["latitude"], c_row["longitude"],
                            text=f"\U0001F4CD {c_row['category']} ({c_row['status']})",
                            marker_color_circle=color, marker_color_outside=color)
                for off in GovernmentOffice.list_all():
                    pass  # offices do not carry lat/long in this schema - listed below instead
                map_widget.set_marker(config.PALANI_LATITUDE, config.PALANI_LONGITUDE,
                                       text="\U0001F3DB\uFE0F Palani - HQ")
            except Exception as e:
                self._map_fallback(inner, f"Map failed to load: {e}")
        else:
            self._map_fallback(inner, "Run: pip install tkintermapview\nfor the interactive zoom/pan map.")

        # ---- Legend Card -------------------------------------------------
        legend_card = dt.card(parent, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        legend_card.pack(fill="x", pady=(16, 0))
        legend = ctk.CTkFrame(legend_card, fg_color="transparent")
        legend.pack(fill="x", padx=16, pady=12)
        ctk.CTkLabel(legend, text="\U0001F3F7\uFE0F  Legend", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED).pack(side="left", padx=(0, 16))
        for label, color in [("Critical", dt.DANGER), ("High", "#FB923C"), ("Normal", dt.WARNING),
                              ("HQ / Offices", dt.ACCENT)]:
            chip = ctk.CTkFrame(legend, fg_color=dt.CARD, corner_radius=dt.RADIUS_PILL,
                                 border_width=1, border_color=dt.BORDER)
            chip.pack(side="left", padx=(0, 10))
            chip_inner = ctk.CTkFrame(chip, fg_color="transparent")
            chip_inner.pack(padx=(10, 12), pady=5)
            ctk.CTkLabel(chip_inner, text="\u25CF", text_color=color, font=(dt.FONT_FAMILY, 14)).pack(side="left")
            ctk.CTkLabel(chip_inner, text=label, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(
                side="left", padx=(6, 0))

        # ---- Location Information / Directory Cards -----------------------
        dt.section_title(parent, "Nearby Government Offices & Hospitals", "Reference directory").pack(
            anchor="w", pady=(24, 12))
        for o in GovernmentOffice.list_all():
            row = dt.card(parent, radius=dt.RADIUS_SM, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=5)
            dt.bind_hover(row, base_border=dt.BORDER, hover_border=dt.ACCENT)
            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", padx=16, pady=12)
            icon_chip = ctk.CTkLabel(left, text="\U0001F3E2", font=(dt.FONT_FAMILY, 15),
                                      fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                                      width=30, height=30, corner_radius=dt.RADIUS_SM)
            icon_chip.pack(side="left", padx=(0, 12))
            ctk.CTkLabel(left, text=f"{o['name']} ({o['office_type']})", font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT).pack(side="left")
            area = f"{o['district']} - {o['taluk']}" if o["taluk"] else f"{o['district']} (district-wide)"
            ctk.CTkLabel(row, text=area, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(side="right", padx=16)
        for h in GovernmentHospital.list_all():
            row = dt.card(parent, radius=dt.RADIUS_SM, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=5)
            dt.bind_hover(row, base_border=dt.BORDER, hover_border=dt.ACCENT)
            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", padx=16, pady=12)
            icon_chip = ctk.CTkLabel(left, text="\U0001F3E5", font=(dt.FONT_FAMILY, 15),
                                      fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                                      width=30, height=30, corner_radius=dt.RADIUS_SM)
            icon_chip.pack(side="left", padx=(0, 12))
            ctk.CTkLabel(left, text=f"{h['name']} ({h['hospital_type']})", font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT).pack(side="left")
            area = f"{h['district']} - {h['taluk']}" if h["taluk"] else f"{h['district']} (district-wide)"
            ctk.CTkLabel(row, text=area, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(side="right", padx=16)

    def _map_fallback(self, inner, reason):
        placeholder = dt.card(inner, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        placeholder.pack(fill="both", expand=True)
        ctk.CTkLabel(placeholder, text="\U0001F5FA\uFE0F", font=(dt.FONT_FAMILY, 40),
                     text_color=dt.ACCENT).pack(pady=(56, 6))
        ctk.CTkLabel(
            placeholder,
            text=f"{config.PALANI_CITY_NAME} Map\n"
                 f"({config.PALANI_LATITUDE}, {config.PALANI_LONGITUDE})\n\n{reason}",
            font=dt.FONT_BODY, text_color=dt.TEXT_MUTED, justify="center",
        ).pack(expand=True, pady=(0, 56))

    # ==================================================================
    # 9) EMERGENCY CONTROL PANEL
    # ==================================================================
    def _page_emergency(self, parent):
        dt.disaster_title_card(parent, "Emergency Control Panel", "Critical cases and disaster alerts").pack(
            fill="x", pady=(0, 20))

        current = get_db().fetch_one("SELECT status FROM disaster_status WHERE id = 1")
        current_status = (current["status"] if current else "NORMAL") or "NORMAL"
        info = config.DISASTER_STATUS_LEVELS.get(current_status, config.DISASTER_STATUS_LEVELS["NORMAL"])
        status_card = dt.disaster_status_badge(
            parent, f"Disaster Status: {info['label']}", info["color"],
            "Update the citywide status for Palani below.")
        status_card.pack(fill="x", pady=(0, 20))
        row = ctk.CTkFrame(status_card, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(0, 16))
        self.disaster_status_dropdown = dt.combo_box(
            row, values=list(config.DISASTER_STATUS_LEVELS.keys()), width=220,
            fg_color=dt.CARD, border_color=dt.BORDER, button_color=dt.PRIMARY,
            button_hover_color=dt.PRIMARY_DARK, text_color=dt.TEXT, dropdown_fg_color=dt.CARD)
        if current:
            self.disaster_status_dropdown.set(current["status"])
        self.disaster_status_dropdown.pack(side="left", padx=(0, 14))
        dt.solid_button(row, "Update Status", width=140, height=36, fg_color=dt.DANGER,
                         hover_color="#B91C1C", command=self._update_disaster_status).pack(side="left")

        dt.section_title(parent, "Critical / Emergency Complaints", "Approve, reject or assign urgent cases").pack(
            anchor="w", pady=(4, 10))
        self.emergency_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.emergency_list_frame.pack(fill="both", expand=True, pady=(0, 22))
        self._refresh_emergency_list()

        dt.section_title(parent, "Publish New Disaster Alert", "Broadcast a critical alert to citizens").pack(
            anchor="w", pady=(4, 10))
        form = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
        form.pack(fill="x", pady=(0, 20))

        self.alert_type_dropdown = dt.combo_box(
            form, values=["Flood", "Cyclone", "Heavy Rain", "Road Closed", "Landslide", "Fire Alert"], width=280,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, button_color=dt.PRIMARY,
            button_hover_color=dt.PRIMARY_DARK, text_color=dt.TEXT, dropdown_fg_color=dt.CARD)
        self.alert_type_dropdown.pack(padx=16, pady=(16, 6), anchor="w")
        self.alert_message_entry = ctk.CTkEntry(form, placeholder_text="Alert Message", width=420,
                                                 fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.alert_message_entry.pack(padx=16, pady=6, anchor="w")
        self.alert_area_entry = ctk.CTkEntry(form, placeholder_text="Affected Area (e.g. 'District Wide')",
                                              width=420, fg_color=dt.CARD_ALT, border_color=dt.BORDER,
                                              text_color=dt.TEXT)
        self.alert_area_entry.pack(padx=16, pady=6, anchor="w")

        target_row = ctk.CTkFrame(form, fg_color="transparent")
        target_row.pack(padx=16, pady=6, anchor="w")
        self.alert_district_entry = ctk.CTkEntry(target_row, placeholder_text="Target District (blank = all)",
                                                  width=290, fg_color=dt.CARD_ALT, border_color=dt.BORDER,
                                                  text_color=dt.TEXT)
        self.alert_district_entry.pack(side="left", padx=(0, 8))
        self.alert_taluk_entry = ctk.CTkEntry(target_row, placeholder_text="Target Taluk (optional)", width=200,
                                               fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.alert_taluk_entry.pack(side="left")

        self.alert_severity_dropdown = dt.combo_box(
            form, values=config.SEVERITY_LEVELS, width=200, fg_color=dt.CARD_ALT, border_color=dt.BORDER,
            button_color=dt.PRIMARY, button_hover_color=dt.PRIMARY_DARK, text_color=dt.TEXT,
            dropdown_fg_color=dt.CARD)
        self.alert_severity_dropdown.pack(padx=16, pady=6, anchor="w")

        alert_btn_row = ctk.CTkFrame(form, fg_color="transparent")
        alert_btn_row.pack(padx=16, pady=(6, 16), anchor="w")
        self.alert_save_btn = dt.solid_button(alert_btn_row, "Publish Alert", width=160, height=40,
                                               fg_color=dt.DANGER, hover_color="#B91C1C",
                                               command=self._add_alert)
        self.alert_save_btn.pack(side="left")
        dt.ghost_button(alert_btn_row, "Cancel Edit", width=120, height=40,
                         command=self._cancel_alert_edit).pack(side="left", padx=(10, 0))

        dt.section_title(parent, "Active Alerts", "Currently published disaster alerts").pack(
            anchor="w", pady=(4, 10))
        self.alerts_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.alerts_list_frame.pack(fill="both", expand=True)
        self._refresh_alerts_list()

    def _refresh_emergency_list(self):
        for w in self.emergency_list_frame.winfo_children():
            w.destroy()
        emergencies = [
            c for c in Complaint.list_all()
            if c["status"] in ACTIVE_STATUSES and (c.get("severity") == "Critical" or c.get("priority") == "Urgent")
        ]
        if not emergencies:
            empty = dt.card(self.emergency_list_frame, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            empty.pack(fill="x", pady=4)
            ctk.CTkLabel(empty, text="No critical or urgent cases right now.", font=dt.FONT_BODY,
                         text_color=dt.SUCCESS).pack(padx=14, pady=18)
            return
        for c in emergencies:
            row = dt.card(self.emergency_list_frame, fg_color=dt.CARD, border_color=dt.DANGER)
            row.pack(fill="x", pady=5)
            top = ctk.CTkFrame(row, fg_color="transparent")
            top.pack(fill="x", padx=16, pady=(12, 2))
            ctk.CTkLabel(top, text=f"\U0001F6A8 {c['ai_title'] or c['category']}", font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT).pack(side="left")
            dt.pill(top, c.get("severity") or c.get("priority") or "Urgent", bg=dt.DANGER).pack(side="right")
            ctk.CTkLabel(row, text=f"ID: {c['complaint_id']}  \u00b7  {c['department']}  \u00b7  Status: {c['status']}",
                         font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(anchor="w", padx=16, pady=(0, 10))

            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(fill="x", padx=16, pady=(0, 14))
            dt.ghost_button(actions, "Approve", width=90, height=32, text_color=dt.SUCCESS, border_color=dt.SUCCESS,
                            command=lambda c=c: self._emergency_approve(c)).pack(side="left", padx=(0, 6))
            dt.ghost_button(actions, "Reject", width=80, height=32, text_color=dt.DANGER, border_color=dt.DANGER,
                            command=lambda c=c: self._emergency_reject(c)).pack(side="left", padx=(0, 6))
            dt.ghost_button(actions, "Assign", width=80, height=32,
                            command=lambda c=c: self._assign_complaint_officer(c)).pack(side="left")

    def _emergency_approve(self, c):
        Complaint.update_status(c["complaint_id"], "Verified")
        messagebox.showinfo("Approved", "Complaint marked as Verified and moved into the active workflow.")
        self._refresh_emergency_list()

    def _emergency_reject(self, c):
        reason = simpledialog.askstring("Reject Complaint", "Reason for rejection:", parent=self)
        if reason is None:
            return
        Complaint.reject(c["complaint_id"], self.admin_user.user_id, reason.strip() or "Rejected by admin")
        messagebox.showinfo("Rejected", "Complaint has been rejected.")
        self._refresh_emergency_list()

    def _update_disaster_status(self):
        status = self.disaster_status_dropdown.get()
        if status not in config.DISASTER_STATUS_LEVELS:
            messagebox.showwarning("Invalid Status", "Please choose a valid disaster status.")
            return
        get_db().execute(
            "UPDATE disaster_status SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = 1", (status,))
        messagebox.showinfo("Updated", f"Disaster status set to {status} for Palani.")

    def _clear_alert_form(self):
        for entry in (self.alert_message_entry, self.alert_area_entry, self.alert_district_entry,
                      self.alert_taluk_entry):
            entry.delete(0, "end")

    def _cancel_alert_edit(self):
        self.alert_editing_id = None
        self.alert_save_btn.configure(text="Publish Alert")
        self._clear_alert_form()

    def _add_alert(self):
        alert_type = self.alert_type_dropdown.get()
        message = self.alert_message_entry.get().strip()
        area = self.alert_area_entry.get().strip()
        district = self.alert_district_entry.get().strip() or None
        taluk = self.alert_taluk_entry.get().strip() or None
        severity = self.alert_severity_dropdown.get()

        if not all([alert_type, message, area, severity]):
            messagebox.showwarning("Missing Details", "Please fill in all alert fields.")
            return

        if self.alert_editing_id:
            get_db().execute(
                "UPDATE disaster_alerts SET alert_type=?, message=?, area=?, severity=?, district=?, taluk=? "
                "WHERE alert_id=?",
                (alert_type, message, area, severity, district, taluk, self.alert_editing_id),
            )
            messagebox.showinfo("Updated", "Disaster alert updated successfully.")
        else:
            get_db().execute(
                "INSERT INTO disaster_alerts (alert_id, alert_type, message, area, severity, district, taluk) "
                "VALUES (?,?,?,?,?,?,?)",
                (generate_generic_id("ALT"), alert_type, message, area, severity, district, taluk),
            )
            messagebox.showinfo("Published", "Disaster alert published successfully.")
        self._cancel_alert_edit()
        self._refresh_alerts_list()

    def _edit_alert(self, alert):
        self.alert_editing_id = alert["alert_id"]
        self._clear_alert_form()
        self.alert_type_dropdown.set(alert["alert_type"])
        self.alert_message_entry.insert(0, alert["message"])
        self.alert_area_entry.insert(0, alert["area"] or "")
        self.alert_district_entry.insert(0, alert["district"] or "")
        self.alert_taluk_entry.insert(0, alert["taluk"] or "")
        self.alert_severity_dropdown.set(alert["severity"])
        self.alert_save_btn.configure(text="Update Alert")

    def _delete_alert(self, alert_id):
        if messagebox.askyesno("Confirm Delete", "Remove this disaster alert from the database?"):
            get_db().execute("DELETE FROM disaster_alerts WHERE alert_id=?", (alert_id,))
            self._refresh_alerts_list()

    def _refresh_alerts_list(self):
        for w in self.alerts_list_frame.winfo_children():
            w.destroy()
        rows = get_db().fetch_all("SELECT * FROM disaster_alerts ORDER BY created_at DESC")
        if not rows:
            empty = dt.card(self.alerts_list_frame, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            empty.pack(fill="x", pady=4)
            ctk.CTkLabel(empty, text="No alerts published yet.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(padx=14, pady=16)
            return
        for r in rows:
            target = (f"{r['district']}" + (f" - {r['taluk']}" if r["taluk"] else "")) if r["district"] else "All Districts"
            title_text = f"{r['alert_type']}  \u00b7  {r['area']}  \u00b7  {r['severity']} severity"
            meta = f"Targets: {target}"
            row = dt.alert_info_card(self.alerts_list_frame, "\U0001F6A8", title_text, r["message"],
                                      meta=meta, color=dt.DANGER)
            row.pack(fill="x", pady=4)
            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(anchor="e", padx=16, pady=(0, 12))
            dt.ghost_button(actions, "Edit", width=70, height=30,
                            command=lambda r=dict(r): self._edit_alert(r)).pack(side="left", padx=(0, 6))
            ctk.CTkButton(actions, text="Delete", width=70, height=30, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_SMALL_BOLD,
                          command=lambda aid=r["alert_id"]: self._delete_alert(aid)).pack(side="left")

    # ==================================================================
    # 10) NOTIFICATIONS (Broadcast / Announcements / Emergency Messages)
    # ==================================================================
    def _page_notifications(self, parent):
        dt.section_title(parent, "Notifications & Broadcasts", "Publish announcements to every citizen").pack(
            anchor="w", pady=(0, 14))

        ann_form = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
        ann_form.pack(fill="x", pady=(0, 20))

        self.announcement_title_entry = ctk.CTkEntry(ann_form, placeholder_text="Title", width=440,
                                                       fg_color=dt.CARD_ALT, border_color=dt.BORDER,
                                                       text_color=dt.TEXT)
        self.announcement_title_entry.pack(padx=16, pady=(16, 6), anchor="w")
        self.announcement_message_box = ctk.CTkTextbox(ann_form, width=540, height=90, fg_color=dt.CARD_ALT,
                                                         border_color=dt.BORDER, text_color=dt.TEXT,
                                                         border_width=1)
        self.announcement_message_box.pack(padx=16, pady=6, anchor="w")
        self.announcement_pinned_var = BooleanVar(value=False)
        ctk.CTkCheckBox(ann_form, text="Pin as Important / Emergency Message",
                         variable=self.announcement_pinned_var, text_color=dt.TEXT,
                         fg_color=dt.PRIMARY, hover_color=dt.PRIMARY_DARK).pack(padx=16, pady=6, anchor="w")

        btn_row = ctk.CTkFrame(ann_form, fg_color="transparent")
        btn_row.pack(padx=16, pady=(6, 16), anchor="w")
        self.announcement_submit_btn = dt.solid_button(btn_row, "Add Announcement", width=180, height=40,
                                                          command=self._save_announcement)
        self.announcement_submit_btn.pack(side="left", padx=(0, 8))
        dt.ghost_button(btn_row, "Clear Form", width=120, height=40,
                         command=self._clear_announcement_form).pack(side="left")

        dt.section_title(parent, "Current Announcements", "Pinned items surface as emergency messages").pack(
            anchor="w", pady=(4, 10))
        self.announcements_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.announcements_list_frame.pack(fill="both", expand=True)
        self._refresh_announcements_list()

    def _clear_announcement_form(self):
        self._editing_announcement_id = None
        self.announcement_title_entry.delete(0, "end")
        self.announcement_message_box.delete("1.0", "end")
        self.announcement_pinned_var.set(False)
        self.announcement_submit_btn.configure(text="Add Announcement")

    def _save_announcement(self):
        title = self.announcement_title_entry.get().strip()
        message = self.announcement_message_box.get("1.0", "end").strip()
        pinned = 1 if self.announcement_pinned_var.get() else 0

        if not message:
            messagebox.showwarning("Missing Details", "Please enter an announcement message.")
            return

        if self._editing_announcement_id:
            get_db().execute(
                """UPDATE announcements SET title = ?, message = ?, pinned = ?,
                       updated_at = CURRENT_TIMESTAMP WHERE announcement_id = ?""",
                (title, message, pinned, self._editing_announcement_id))
            messagebox.showinfo("Updated", "Announcement updated successfully.")
        else:
            get_db().execute(
                "INSERT INTO announcements (announcement_id, title, message, pinned) VALUES (?,?,?,?)",
                (generate_generic_id("ANN"), title, message, pinned))
            messagebox.showinfo("Added", "Announcement published successfully.")

        self._clear_announcement_form()
        self._refresh_announcements_list()

    def _edit_announcement(self, row):
        self._editing_announcement_id = row["announcement_id"]
        self.announcement_title_entry.delete(0, "end")
        self.announcement_title_entry.insert(0, row["title"] or "")
        self.announcement_message_box.delete("1.0", "end")
        self.announcement_message_box.insert("1.0", row["message"] or "")
        self.announcement_pinned_var.set(bool(row["pinned"]))
        self.announcement_submit_btn.configure(text="Update Announcement")

    def _delete_announcement(self, announcement_id):
        if not messagebox.askyesno("Delete Announcement", "Delete this announcement permanently?"):
            return
        get_db().execute("DELETE FROM announcements WHERE announcement_id = ?", (announcement_id,))
        if self._editing_announcement_id == announcement_id:
            self._clear_announcement_form()
        self._refresh_announcements_list()

    def _toggle_pin_announcement(self, row):
        new_val = 0 if row["pinned"] else 1
        get_db().execute(
            "UPDATE announcements SET pinned = ?, updated_at = CURRENT_TIMESTAMP WHERE announcement_id = ?",
            (new_val, row["announcement_id"]))
        self._refresh_announcements_list()

    def _refresh_announcements_list(self):
        for w in self.announcements_list_frame.winfo_children():
            w.destroy()
        rows = get_db().fetch_all("SELECT * FROM announcements ORDER BY pinned DESC, created_at DESC")
        if not rows:
            empty = dt.card(self.announcements_list_frame, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            empty.pack(fill="x", pady=4)
            ctk.CTkLabel(empty, text="No announcements yet.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(padx=14, pady=14)
            return
        for r in rows:
            row_card = dt.card(self.announcements_list_frame, fg_color=dt.CARD,
                                border_color=dt.ACCENT if r["pinned"] else dt.BORDER)
            row_card.pack(fill="x", pady=5)
            title_text = (r["title"] or "Announcement") + ("  \U0001F4CC" if r["pinned"] else "")
            ctk.CTkLabel(row_card, text=title_text, font=dt.FONT_BODY_BOLD, text_color=dt.TEXT).pack(
                anchor="w", padx=14, pady=(10, 2))
            ctk.CTkLabel(row_card, text=r["message"], font=dt.FONT_BODY, text_color=dt.TEXT_MUTED, wraplength=820,
                         justify="left").pack(anchor="w", padx=14, pady=(0, 6))

            btn_row = ctk.CTkFrame(row_card, fg_color="transparent")
            btn_row.pack(anchor="w", padx=14, pady=(0, 10))
            dt.ghost_button(btn_row, "Edit", width=70, height=28,
                            command=lambda r=r: self._edit_announcement(r)).pack(side="left", padx=(0, 6))
            dt.ghost_button(btn_row, "Unpin" if r["pinned"] else "Pin", width=70, height=28,
                            command=lambda r=r: self._toggle_pin_announcement(r)).pack(side="left", padx=(0, 6))
            ctk.CTkButton(btn_row, text="Delete", width=70, height=28, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_SMALL_BOLD,
                          command=lambda r=r: self._delete_announcement(r["announcement_id"])).pack(side="left")

    # ==================================================================
    # 11) ACTIVITY LOGS (derived read-only, no new schema/tables)
    # ==================================================================
    def _page_logs(self, parent):
        dt.section_title(parent, "Activity Logs", "Recent activity across the platform").pack(
            anchor="w", pady=(0, 14))

        dt.section_title(parent, "Admin Logs", "Recent content published by administrators").pack(
            anchor="w", pady=(0, 10))
        admin_events = []
        for r in get_db().fetch_all("SELECT * FROM announcements ORDER BY updated_at DESC LIMIT 8"):
            admin_events.append((r["updated_at"], f"\U0001F4E2 Announcement '{r['title'] or 'Untitled'}' updated"))
        for r in get_db().fetch_all("SELECT * FROM disaster_alerts ORDER BY created_at DESC LIMIT 8"):
            admin_events.append((r["created_at"], f"\U0001F6A8 Disaster alert published: {r['alert_type']} ({r['area']})"))
        admin_events.sort(key=lambda x: x[0] or "", reverse=True)
        self._render_log_rows(parent, admin_events[:10], "No admin activity recorded yet.")

        dt.section_title(parent, "Officer Logs", "Officer onboarding and case handling").pack(
            anchor="w", pady=(18, 10))
        officer_events = []
        for o in Officer.list_all()[:8]:
            officer_events.append((None, f"\U0001F46E {o.full_name} ({o.officer_id}) added to {o.department}"))
        for c in get_db().fetch_all(
                "SELECT * FROM complaints WHERE officer_id IS NOT NULL ORDER BY updated_at DESC LIMIT 8"):
            officer_events.append((c["updated_at"], f"\U0001F4CB Officer {c['officer_id']} updated complaint "
                                                      f"{c['complaint_id']} to '{c['status']}'"))
        officer_events.sort(key=lambda x: x[0] or "", reverse=True)
        self._render_log_rows(parent, officer_events[:10], "No officer activity recorded yet.")

        dt.section_title(parent, "Citizen Activity", "Recent registrations and complaint filings").pack(
            anchor="w", pady=(18, 10))
        citizen_events = []
        for u in get_db().fetch_all("SELECT * FROM users WHERE role = 'citizen' ORDER BY created_at DESC LIMIT 8"):
            citizen_events.append((u["created_at"], f"\U0001F195 {u['full_name']} registered"))
        for c in get_db().fetch_all("SELECT * FROM complaints ORDER BY created_at DESC LIMIT 8"):
            citizen_events.append((c["created_at"], f"\U0001F4C4 New complaint filed: {c['category']} ({c['complaint_id']})"))
        citizen_events.sort(key=lambda x: x[0] or "", reverse=True)
        self._render_log_rows(parent, citizen_events[:10], "No citizen activity recorded yet.")

    def _render_log_rows(self, parent, events, empty_text):
        if not events:
            ctk.CTkLabel(parent, text=empty_text, font=dt.FONT_BODY, text_color=dt.TEXT_MUTED).pack(
                anchor="w", pady=(0, 6))
            return
        for ts, text in events:
            row = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=text, font=dt.FONT_SMALL, text_color=dt.TEXT).pack(
                side="left", padx=14, pady=8)
            ctk.CTkLabel(row, text=ts or "\u2014", font=dt.FONT_SMALL, text_color=dt.TEXT_FAINT).pack(
                side="right", padx=14)

    # ==================================================================
    # DIRECTORY - Departments / Schemes / Government Events / Offices / Hospitals
    # ==================================================================
    def _page_directory(self, parent):
        dt.section_title(parent, "Departments", "Government departments handling complaints").pack(
            anchor="w", pady=(0, 10))
        for r in get_db().fetch_all("SELECT * FROM departments ORDER BY name"):
            row = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=r["name"], font=dt.FONT_BODY, text_color=dt.TEXT).pack(
                side="left", padx=14, pady=10)
            ctk.CTkLabel(row, text=r["contact_email"], font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(
                side="right", padx=14)

        dt.section_title(parent, "Schemes", "Add and browse government schemes").pack(anchor="w", pady=(22, 10))
        scheme_form = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
        scheme_form.pack(fill="x", pady=(0, 10))
        self.scheme_category = dt.combo_box(
            scheme_form, values=["Student Schemes", "Women Schemes", "Farmer Schemes", "Startup Schemes",
                                 "Scholarship Schemes"], width=280, fg_color=dt.CARD_ALT, border_color=dt.BORDER,
            button_color=dt.PRIMARY, button_hover_color=dt.PRIMARY_DARK, text_color=dt.TEXT,
            dropdown_fg_color=dt.CARD)
        self.scheme_category.pack(padx=16, pady=(16, 6), anchor="w")
        self.scheme_name = ctk.CTkEntry(scheme_form, placeholder_text="Scheme Name", width=420,
                                          fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.scheme_name.pack(padx=16, pady=6, anchor="w")
        self.scheme_eligibility = ctk.CTkEntry(scheme_form, placeholder_text="Eligibility", width=420,
                                                fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.scheme_eligibility.pack(padx=16, pady=6, anchor="w")
        self.scheme_benefits = ctk.CTkEntry(scheme_form, placeholder_text="Benefits", width=420,
                                             fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.scheme_benefits.pack(padx=16, pady=6, anchor="w")
        self.scheme_docs = ctk.CTkEntry(scheme_form, placeholder_text="Documents Required", width=420,
                                         fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.scheme_docs.pack(padx=16, pady=6, anchor="w")
        scheme_btn_row = ctk.CTkFrame(scheme_form, fg_color="transparent")
        scheme_btn_row.pack(padx=16, pady=(6, 16), anchor="w")
        self.scheme_save_btn = dt.solid_button(scheme_btn_row, "Add Scheme", width=160, height=40,
                                                command=self._add_scheme)
        self.scheme_save_btn.pack(side="left")
        dt.ghost_button(scheme_btn_row, "Cancel Edit", width=120, height=40,
                         command=self._cancel_scheme_edit).pack(side="left", padx=(10, 0))

        self.schemes_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.schemes_list_frame.pack(fill="both", expand=True, pady=(0, 10))
        self._refresh_schemes()

        dt.section_title(parent, "Government Events", "Camps, fairs and public events").pack(
            anchor="w", pady=(22, 10))
        event_form = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
        event_form.pack(fill="x", pady=(0, 10))
        self.event_type_dropdown = dt.combo_box(
            event_form, values=["Medical Camp", "Blood Donation Camp", "Vaccination Camp", "Job Fair",
                                "Skill Development Camp", "Scholarship Camp"], width=280,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, button_color=dt.PRIMARY,
            button_hover_color=dt.PRIMARY_DARK, text_color=dt.TEXT, dropdown_fg_color=dt.CARD)
        self.event_type_dropdown.pack(padx=16, pady=(16, 6), anchor="w")
        self.event_title_entry = ctk.CTkEntry(event_form, placeholder_text="Event Title", width=420,
                                               fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.event_title_entry.pack(padx=16, pady=6, anchor="w")
        self.event_location_entry = ctk.CTkEntry(event_form, placeholder_text="Location", width=420,
                                                   fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.event_location_entry.pack(padx=16, pady=6, anchor="w")
        self.event_date_entry = ctk.CTkEntry(event_form, placeholder_text="Date (YYYY-MM-DD)", width=220,
                                              fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.event_date_entry.pack(padx=16, pady=6, anchor="w")
        self.event_desc_entry = ctk.CTkEntry(event_form, placeholder_text="Description", width=420,
                                              fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.event_desc_entry.pack(padx=16, pady=6, anchor="w")
        event_btn_row = ctk.CTkFrame(event_form, fg_color="transparent")
        event_btn_row.pack(padx=16, pady=(6, 16), anchor="w")
        self.event_save_btn = dt.solid_button(event_btn_row, "Add Event", width=160, height=40,
                                               command=self._add_event)
        self.event_save_btn.pack(side="left")
        dt.ghost_button(event_btn_row, "Cancel Edit", width=120, height=40,
                         command=self._cancel_event_edit).pack(side="left", padx=(10, 0))

        self.events_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.events_list_frame.pack(fill="both", expand=True, pady=(0, 10))
        self._refresh_events()

        dt.section_title(parent, "Nearby Government Offices", "Add / edit / delete office listings").pack(
            anchor="w", pady=(22, 10))
        office_form = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
        office_form.pack(fill="x", pady=(0, 10))
        self.office_name_entry = ctk.CTkEntry(office_form, placeholder_text="Office Name", width=420,
                                               fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.office_name_entry.pack(padx=16, pady=(16, 6), anchor="w")
        self.office_type_entry = ctk.CTkEntry(office_form, placeholder_text="Office Type (e.g. Taluk Office, RTO)",
                                               width=420, fg_color=dt.CARD_ALT, border_color=dt.BORDER,
                                               text_color=dt.TEXT)
        self.office_type_entry.pack(padx=16, pady=6, anchor="w")
        self.office_address_entry = ctk.CTkEntry(office_form, placeholder_text="Address", width=420,
                                                  fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.office_address_entry.pack(padx=16, pady=6, anchor="w")
        self.office_phone_entry = ctk.CTkEntry(office_form, placeholder_text="Phone", width=300,
                                                fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.office_phone_entry.pack(padx=16, pady=6, anchor="w")
        self.office_district_entry = ctk.CTkEntry(
            office_form, placeholder_text="District (must match citizen's registered district)", width=420,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.office_district_entry.pack(padx=16, pady=6, anchor="w")
        self.office_taluk_entry = ctk.CTkEntry(
            office_form, placeholder_text="Taluk (optional - blank for district-wide)", width=420,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.office_taluk_entry.pack(padx=16, pady=6, anchor="w")
        office_btn_row = ctk.CTkFrame(office_form, fg_color="transparent")
        office_btn_row.pack(padx=16, pady=(6, 16), anchor="w")
        self.office_save_btn = dt.solid_button(office_btn_row, "Add Office", width=160, height=40,
                                                 command=self._save_office)
        self.office_save_btn.pack(side="left")
        dt.ghost_button(office_btn_row, "Cancel Edit", width=120, height=40,
                         command=self._cancel_office_edit).pack(side="left", padx=(10, 0))

        self.offices_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.offices_list_frame.pack(fill="both", expand=True, pady=(0, 10))
        self._refresh_offices()

        dt.section_title(parent, "Nearby Government Hospitals", "Add / edit / delete hospital listings").pack(
            anchor="w", pady=(22, 10))
        hosp_form = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
        hosp_form.pack(fill="x", pady=(0, 10))
        self.hospital_name_entry = ctk.CTkEntry(hosp_form, placeholder_text="Hospital Name", width=420,
                                                 fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.hospital_name_entry.pack(padx=16, pady=(16, 6), anchor="w")
        self.hospital_type_entry = ctk.CTkEntry(
            hosp_form, placeholder_text="Hospital Type (e.g. Government Hospital, PHC)", width=420,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.hospital_type_entry.pack(padx=16, pady=6, anchor="w")
        self.hospital_address_entry = ctk.CTkEntry(hosp_form, placeholder_text="Address", width=420,
                                                     fg_color=dt.CARD_ALT, border_color=dt.BORDER,
                                                     text_color=dt.TEXT)
        self.hospital_address_entry.pack(padx=16, pady=6, anchor="w")
        self.hospital_phone_entry = ctk.CTkEntry(hosp_form, placeholder_text="Phone", width=300,
                                                  fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.hospital_phone_entry.pack(padx=16, pady=6, anchor="w")
        self.hospital_district_entry = ctk.CTkEntry(
            hosp_form, placeholder_text="District (must match citizen's registered district)", width=420,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.hospital_district_entry.pack(padx=16, pady=6, anchor="w")
        self.hospital_taluk_entry = ctk.CTkEntry(
            hosp_form, placeholder_text="Taluk (optional - blank for district-wide)", width=420,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.hospital_taluk_entry.pack(padx=16, pady=6, anchor="w")
        hosp_btn_row = ctk.CTkFrame(hosp_form, fg_color="transparent")
        hosp_btn_row.pack(padx=16, pady=(6, 16), anchor="w")
        self.hospital_save_btn = dt.solid_button(hosp_btn_row, "Add Hospital", width=160, height=40,
                                                   command=self._save_hospital)
        self.hospital_save_btn.pack(side="left")
        dt.ghost_button(hosp_btn_row, "Cancel Edit", width=120, height=40,
                         command=self._cancel_hospital_edit).pack(side="left", padx=(10, 0))

        self.hospitals_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.hospitals_list_frame.pack(fill="both", expand=True)
        self._refresh_hospitals()

    def _clear_scheme_form(self):
        for entry in (self.scheme_name, self.scheme_eligibility, self.scheme_benefits, self.scheme_docs):
            entry.delete(0, "end")

    def _cancel_scheme_edit(self):
        self.scheme_editing_id = None
        self.scheme_save_btn.configure(text="Add Scheme")
        self._clear_scheme_form()

    def _add_scheme(self):
        category = self.scheme_category.get()
        name = self.scheme_name.get().strip()
        eligibility = self.scheme_eligibility.get().strip()
        benefits = self.scheme_benefits.get().strip()
        docs = self.scheme_docs.get().strip()
        if not all([category, name, eligibility, benefits, docs]):
            messagebox.showwarning("Missing Details", "Please fill in all scheme fields.")
            return
        if self.scheme_editing_id:
            get_db().execute(
                """UPDATE schemes SET category=?, name=?, eligibility=?, benefits=?, documents_required=?
                   WHERE scheme_id=?""",
                (category, name, eligibility, benefits, docs, self.scheme_editing_id))
            messagebox.showinfo("Updated", "Government scheme updated successfully.")
        else:
            get_db().execute(
                """INSERT INTO schemes (scheme_id, category, name, eligibility, benefits, documents_required)
                   VALUES (?,?,?,?,?,?)""",
                (generate_generic_id("SCH"), category, name, eligibility, benefits, docs))
            messagebox.showinfo("Added", "Government scheme added successfully.")
        self._cancel_scheme_edit()
        self._refresh_schemes()

    def _edit_scheme(self, scheme):
        self.scheme_editing_id = scheme["scheme_id"]
        self._clear_scheme_form()
        self.scheme_category.set(scheme["category"])
        self.scheme_name.insert(0, scheme["name"])
        self.scheme_eligibility.insert(0, scheme["eligibility"] or "")
        self.scheme_benefits.insert(0, scheme["benefits"] or "")
        self.scheme_docs.insert(0, scheme["documents_required"] or "")
        self.scheme_save_btn.configure(text="Update Scheme")

    def _delete_scheme(self, scheme_id):
        if messagebox.askyesno("Confirm Delete", "Remove this scheme from the database?"):
            get_db().execute("DELETE FROM schemes WHERE scheme_id=?", (scheme_id,))
            self._refresh_schemes()

    def _refresh_schemes(self):
        for w in self.schemes_list_frame.winfo_children():
            w.destroy()
        for r in get_db().fetch_all("SELECT * FROM schemes ORDER BY category"):
            row = dt.card(self.schemes_list_frame, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=f"{r['name']} ({r['category']})", font=dt.FONT_SMALL,
                         text_color=dt.TEXT).pack(side="left", anchor="w", padx=14, pady=8)
            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(side="right", padx=14)
            dt.ghost_button(actions, "Edit", width=70, height=30,
                            command=lambda r=dict(r): self._edit_scheme(r)).pack(side="left", padx=(0, 6))
            ctk.CTkButton(actions, text="Delete", width=70, height=30, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_SMALL_BOLD,
                          command=lambda sid=r["scheme_id"]: self._delete_scheme(sid)).pack(side="left")

    def _clear_event_form(self):
        for entry in (self.event_title_entry, self.event_location_entry, self.event_date_entry,
                      self.event_desc_entry):
            entry.delete(0, "end")

    def _cancel_event_edit(self):
        self.event_editing_id = None
        self.event_save_btn.configure(text="Add Event")
        self._clear_event_form()

    def _add_event(self):
        event_type = self.event_type_dropdown.get()
        title = self.event_title_entry.get().strip()
        location = self.event_location_entry.get().strip()
        date = self.event_date_entry.get().strip()
        desc = self.event_desc_entry.get().strip()
        if not all([event_type, title, location, date]):
            messagebox.showwarning("Missing Details", "Please fill in all required event fields.")
            return
        if self.event_editing_id:
            get_db().execute(
                """UPDATE government_events SET event_type=?, title=?, location=?, event_date=?, description=?
                   WHERE event_id=?""",
                (event_type, title, location, date, desc, self.event_editing_id))
            messagebox.showinfo("Updated", "Government event updated successfully.")
        else:
            get_db().execute(
                """INSERT INTO government_events (event_id, event_type, title, location, event_date, description)
                   VALUES (?,?,?,?,?,?)""",
                (generate_generic_id("EVT"), event_type, title, location, date, desc))
            messagebox.showinfo("Added", "Government event added successfully.")
        self._cancel_event_edit()
        self._refresh_events()

    def _edit_event(self, event):
        self.event_editing_id = event["event_id"]
        self._clear_event_form()
        self.event_type_dropdown.set(event["event_type"])
        self.event_title_entry.insert(0, event["title"])
        self.event_location_entry.insert(0, event["location"] or "")
        self.event_date_entry.insert(0, event["event_date"] or "")
        self.event_desc_entry.insert(0, event["description"] or "")
        self.event_save_btn.configure(text="Update Event")

    def _delete_event(self, event_id):
        if messagebox.askyesno("Confirm Delete", "Remove this event from the database?"):
            get_db().execute("DELETE FROM government_events WHERE event_id=?", (event_id,))
            self._refresh_events()

    def _refresh_events(self):
        for w in self.events_list_frame.winfo_children():
            w.destroy()
        for r in get_db().fetch_all("SELECT * FROM government_events ORDER BY event_date"):
            row = dt.card(self.events_list_frame, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=f"{r['title']} - {r['event_date']}", font=dt.FONT_SMALL,
                         text_color=dt.TEXT).pack(side="left", anchor="w", padx=14, pady=8)
            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(side="right", padx=14)
            dt.ghost_button(actions, "Edit", width=70, height=30,
                            command=lambda r=dict(r): self._edit_event(r)).pack(side="left", padx=(0, 6))
            ctk.CTkButton(actions, text="Delete", width=70, height=30, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_SMALL_BOLD,
                          command=lambda eid=r["event_id"]: self._delete_event(eid)).pack(side="left")

    def _clear_office_form(self):
        for entry in (self.office_name_entry, self.office_type_entry, self.office_address_entry,
                      self.office_phone_entry, self.office_district_entry, self.office_taluk_entry):
            entry.delete(0, "end")

    def _cancel_office_edit(self):
        self.office_editing_id = None
        self.office_save_btn.configure(text="Add Office")
        self._clear_office_form()

    def _save_office(self):
        name = self.office_name_entry.get().strip()
        office_type = self.office_type_entry.get().strip()
        address = self.office_address_entry.get().strip()
        phone = self.office_phone_entry.get().strip()
        district = self.office_district_entry.get().strip()
        taluk = self.office_taluk_entry.get().strip() or None
        if not all([name, office_type, address, phone, district]):
            messagebox.showwarning("Missing Details", "Please fill in all office fields (Taluk is optional).")
            return
        if self.office_editing_id:
            GovernmentOffice.update(self.office_editing_id, name, office_type, address, phone, district, taluk)
            messagebox.showinfo("Updated", "Government office updated successfully.")
        else:
            GovernmentOffice.add(name, office_type, address, phone, district, taluk)
            messagebox.showinfo("Added", "Government office added successfully.")
        self._cancel_office_edit()
        self._refresh_offices()

    def _edit_office(self, office):
        self.office_editing_id = office["office_id"]
        self._clear_office_form()
        self.office_name_entry.insert(0, office["name"])
        self.office_type_entry.insert(0, office["office_type"])
        self.office_address_entry.insert(0, office["address"] or "")
        self.office_phone_entry.insert(0, office["phone"] or "")
        self.office_district_entry.insert(0, office["district"] or "")
        self.office_taluk_entry.insert(0, office["taluk"] or "")
        self.office_save_btn.configure(text="Update Office")

    def _delete_office(self, office_id):
        if messagebox.askyesno("Confirm Delete", "Remove this office from the database?"):
            GovernmentOffice.delete(office_id)
            self._refresh_offices()

    def _refresh_offices(self):
        for w in self.offices_list_frame.winfo_children():
            w.destroy()
        for o in GovernmentOffice.list_all():
            row = dt.card(self.offices_list_frame, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=4)
            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=14, pady=8)
            ctk.CTkLabel(info, text=f"{o['name']} ({o['office_type']})", font=dt.FONT_BODY,
                         text_color=dt.TEXT).pack(anchor="w")
            area = f"{o['district']} - {o['taluk']}" if o["taluk"] else f"{o['district']} (district-wide)"
            ctk.CTkLabel(info, text=area, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(anchor="w")
            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(side="right", padx=14)
            dt.ghost_button(actions, "Edit", width=70, height=30,
                            command=lambda o=o: self._edit_office(o)).pack(side="left", padx=(0, 6))
            ctk.CTkButton(actions, text="Delete", width=70, height=30, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_SMALL_BOLD,
                          command=lambda oid=o["office_id"]: self._delete_office(oid)).pack(side="left")

    def _clear_hospital_form(self):
        for entry in (self.hospital_name_entry, self.hospital_type_entry, self.hospital_address_entry,
                      self.hospital_phone_entry, self.hospital_district_entry, self.hospital_taluk_entry):
            entry.delete(0, "end")

    def _cancel_hospital_edit(self):
        self.hospital_editing_id = None
        self.hospital_save_btn.configure(text="Add Hospital")
        self._clear_hospital_form()

    def _save_hospital(self):
        name = self.hospital_name_entry.get().strip()
        hospital_type = self.hospital_type_entry.get().strip()
        address = self.hospital_address_entry.get().strip()
        phone = self.hospital_phone_entry.get().strip()
        district = self.hospital_district_entry.get().strip()
        taluk = self.hospital_taluk_entry.get().strip() or None
        if not all([name, hospital_type, address, phone, district]):
            messagebox.showwarning("Missing Details", "Please fill in all hospital fields (Taluk is optional).")
            return
        if self.hospital_editing_id:
            GovernmentHospital.update(self.hospital_editing_id, name, hospital_type, address, phone, district, taluk)
            messagebox.showinfo("Updated", "Government hospital updated successfully.")
        else:
            GovernmentHospital.add(name, hospital_type, address, phone, district, taluk)
            messagebox.showinfo("Added", "Government hospital added successfully.")
        self._cancel_hospital_edit()
        self._refresh_hospitals()

    def _edit_hospital(self, hospital):
        self.hospital_editing_id = hospital["hospital_id"]
        self._clear_hospital_form()
        self.hospital_name_entry.insert(0, hospital["name"])
        self.hospital_type_entry.insert(0, hospital["hospital_type"])
        self.hospital_address_entry.insert(0, hospital["address"] or "")
        self.hospital_phone_entry.insert(0, hospital["phone"] or "")
        self.hospital_district_entry.insert(0, hospital["district"] or "")
        self.hospital_taluk_entry.insert(0, hospital["taluk"] or "")
        self.hospital_save_btn.configure(text="Update Hospital")

    def _delete_hospital(self, hospital_id):
        if messagebox.askyesno("Confirm Delete", "Remove this hospital from the database?"):
            GovernmentHospital.delete(hospital_id)
            self._refresh_hospitals()

    def _refresh_hospitals(self):
        for w in self.hospitals_list_frame.winfo_children():
            w.destroy()
        for h in GovernmentHospital.list_all():
            row = dt.card(self.hospitals_list_frame, fg_color=dt.CARD, border_color=dt.BORDER)
            row.pack(fill="x", pady=4)
            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=14, pady=8)
            ctk.CTkLabel(info, text=f"{h['name']} ({h['hospital_type']})", font=dt.FONT_BODY,
                         text_color=dt.TEXT).pack(anchor="w")
            area = f"{h['district']} - {h['taluk']}" if h["taluk"] else f"{h['district']} (district-wide)"
            ctk.CTkLabel(info, text=area, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(anchor="w")
            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(side="right", padx=14)
            dt.ghost_button(actions, "Edit", width=70, height=30,
                            command=lambda h=h: self._edit_hospital(h)).pack(side="left", padx=(0, 6))
            ctk.CTkButton(actions, text="Delete", width=70, height=30, corner_radius=dt.RADIUS_SM,
                          fg_color=dt.DANGER, hover_color="#B91C1C", font=dt.FONT_SMALL_BOLD,
                          command=lambda hid=h["hospital_id"]: self._delete_hospital(hid)).pack(side="left")

    # ==================================================================
    # 12) SYSTEM SETTINGS
    # ==================================================================
    # ==================================================================
    # 12b) ADMIN ACCOUNT SETTINGS - change own login username/password.
    # Reuses the existing `users` table (role='admin' row) and the same
    # hash_password()/verify_password() helpers already used everywhere
    # else in the app - no new tables, no schema changes.
    # ==================================================================
    def _page_profile(self, parent):
        dt.section_title(parent, "Account Settings", "Manage your own Admin login credentials").pack(
            anchor="w", pady=(0, 16))

        grid = ctk.CTkFrame(parent, fg_color="transparent")
        grid.pack(fill="x")
        for col in range(2):
            grid.grid_columnconfigure(col, weight=1)

        # ---- Current identity summary --------------------------------
        info_card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER)
        info_card.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=6, pady=6)
        ctk.CTkLabel(info_card, text="\U0001F464 Signed in as", font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT).pack(anchor="w", padx=16, pady=(14, 4))
        for label, value in [("Full Name", self.admin_user.full_name),
                              ("Admin ID", self.admin_user.user_id),
                              ("Current Username (Email)", self.admin_user.email)]:
            row = ctk.CTkFrame(info_card, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=2)
            ctk.CTkLabel(row, text=label, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         width=190, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=str(value), font=dt.FONT_SMALL, text_color=dt.TEXT).pack(side="left")
        ctk.CTkLabel(info_card, text="", height=8).pack()

        # ---- Change Username -------------------------------------------
        user_card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER)
        user_card.grid(row=1, column=0, sticky="nsew", padx=6, pady=6)
        ctk.CTkLabel(user_card, text="\u270F\uFE0F Change Username", font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT).pack(anchor="w", padx=16, pady=(14, 4))
        ctk.CTkLabel(user_card, text="This is the ID/Email you use to sign in.", font=dt.FONT_SMALL,
                     text_color=dt.TEXT_MUTED, wraplength=340, justify="left").pack(
            anchor="w", padx=16, pady=(0, 8))

        self.admin_new_username_entry = ctk.CTkEntry(
            user_card, placeholder_text="New Username (Email)", width=300,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.admin_new_username_entry.pack(anchor="w", padx=16, pady=6)

        dt.solid_button(user_card, "Update Username", width=180, height=40,
                         command=self._update_admin_username).pack(padx=16, pady=(6, 16), anchor="w")

        # ---- Change Password ---------------------------------------------
        pwd_card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER)
        pwd_card.grid(row=1, column=1, sticky="nsew", padx=6, pady=6)
        ctk.CTkLabel(pwd_card, text="\U0001F512 Change Password", font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT).pack(anchor="w", padx=16, pady=(14, 4))
        ctk.CTkLabel(pwd_card, text="Your current password is required to set a new one.",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, wraplength=340, justify="left").pack(
            anchor="w", padx=16, pady=(0, 8))

        self.admin_current_pwd_entry = ctk.CTkEntry(
            pwd_card, placeholder_text="Current Password", show="*", width=300,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.admin_current_pwd_entry.pack(anchor="w", padx=16, pady=4)

        self.admin_new_pwd_entry = ctk.CTkEntry(
            pwd_card, placeholder_text="New Password", show="*", width=300,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.admin_new_pwd_entry.pack(anchor="w", padx=16, pady=4)

        self.admin_confirm_pwd_entry = ctk.CTkEntry(
            pwd_card, placeholder_text="Confirm New Password", show="*", width=300,
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT)
        self.admin_confirm_pwd_entry.pack(anchor="w", padx=16, pady=4)

        dt.solid_button(pwd_card, "Update Password", width=180, height=40,
                         command=self._update_admin_password).pack(padx=16, pady=(6, 16), anchor="w")

    def _update_admin_username(self):
        new_username = self.admin_new_username_entry.get().strip()
        if not new_username:
            messagebox.showwarning("Missing Details", "Please enter a new username.")
            return
        try:
            saved_username = User.update_username(self.admin_user.user_id, new_username)
        except ValueError as e:
            messagebox.showerror("Update Failed", str(e))
            return

        # Keep the in-memory session object in sync so the new username
        # is reflected immediately without requiring a re-login, while
        # the database is what the *next* login will actually check.
        self.admin_user.email = saved_username
        self.admin_new_username_entry.delete(0, "end")
        messagebox.showinfo(
            "Username Updated",
            f"Your username has been updated to:\n{saved_username}\n\n"
            "Use this for your next login.",
        )
        self._refresh_current_page()

    def _update_admin_password(self):
        current_pwd = self.admin_current_pwd_entry.get().strip()
        new_pwd = self.admin_new_pwd_entry.get().strip()
        confirm_pwd = self.admin_confirm_pwd_entry.get().strip()

        if not current_pwd or not new_pwd or not confirm_pwd:
            messagebox.showwarning("Missing Details", "Please fill in all password fields.")
            return
        if new_pwd != confirm_pwd:
            messagebox.showerror("Update Failed", "New Password and Confirm Password do not match.")
            return

        try:
            User.change_password(self.admin_user.user_id, current_pwd, new_pwd)
        except ValueError as e:
            messagebox.showerror("Update Failed", str(e))
            return

        for entry in (self.admin_current_pwd_entry, self.admin_new_pwd_entry, self.admin_confirm_pwd_entry):
            entry.delete(0, "end")
        messagebox.showinfo("Password Updated", "Your password has been updated. Use it for your next login.")

    def _page_settings(self, parent):
        dt.section_title(parent, "System Settings", "Application, AI, email, database and security configuration").pack(
            anchor="w", pady=(0, 16))

        grid = ctk.CTkFrame(parent, fg_color="transparent")
        grid.pack(fill="x")
        for col in range(2):
            grid.grid_columnconfigure(col, weight=1)

        # AI Settings
        ai_card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER)
        ai_card.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        ctk.CTkLabel(ai_card, text="\U0001F916 AI Settings", font=dt.FONT_BODY_BOLD, text_color=dt.TEXT).pack(
            anchor="w", padx=16, pady=(14, 4))
        for mod in ["Complaint Classifier", "Severity & Priority Engine", "Fake Complaint Detector",
                    "Image Analysis", "AI Chatbot"]:
            row = ctk.CTkFrame(ai_card, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=2)
            ctk.CTkLabel(row, text=mod, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(side="left")
            dt.pill(row, "Active", bg=dt.SUCCESS, font=dt.FONT_SMALL).pack(side="right")
        ctk.CTkLabel(ai_card, text="", height=6).pack()

        # Email settings
        email_card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER)
        email_card.grid(row=0, column=1, sticky="nsew", padx=6, pady=6)
        ctk.CTkLabel(email_card, text="\u2709\uFE0F Email Settings", font=dt.FONT_BODY_BOLD, text_color=dt.TEXT).pack(
            anchor="w", padx=16, pady=(14, 4))
        ctk.CTkLabel(email_card, text=f"Admin Contact: {config.ADMIN_EMAIL}", font=dt.FONT_SMALL,
                     text_color=dt.TEXT_MUTED).pack(anchor="w", padx=16, pady=2)
        ctk.CTkLabel(email_card, text="Status update, in-progress and completion review emails "
                                       "are sent automatically by the officer workflow.",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, wraplength=380, justify="left").pack(
            anchor="w", padx=16, pady=(2, 14))

        # Database Backup
        db_card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER)
        db_card.grid(row=1, column=0, sticky="nsew", padx=6, pady=6)
        ctk.CTkLabel(db_card, text="\U0001F5C4\uFE0F Database Backup", font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT).pack(anchor="w", padx=16, pady=(14, 4))
        ctk.CTkLabel(db_card, text=f"Live database file: {config.DATABASE_PATH}", font=dt.FONT_SMALL,
                     text_color=dt.TEXT_MUTED, wraplength=380, justify="left").pack(anchor="w", padx=16, pady=2)
        dt.solid_button(db_card, "Create Backup Copy", width=180, height=38,
                         command=self._backup_database).pack(padx=16, pady=(8, 16), anchor="w")

        # Security
        sec_card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER)
        sec_card.grid(row=1, column=1, sticky="nsew", padx=6, pady=6)
        ctk.CTkLabel(sec_card, text="\U0001F512 Security", font=dt.FONT_BODY_BOLD, text_color=dt.TEXT).pack(
            anchor="w", padx=16, pady=(14, 4))
        ctk.CTkLabel(sec_card,
                     text="Passwords are stored using a salted SHA-256 hash with an additional app-level "
                          "pepper. Plaintext passwords are never written to the database.",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, wraplength=380, justify="left").pack(
            anchor="w", padx=16, pady=(2, 14))

        # Theme Mode - shared widget, reused (not duplicated) across every
        # dashboard's Settings page. See gui/theme_settings_widget.py.
        current_mode = get_saved_mode()
        build_theme_settings_card(parent, self.master).pack(fill="x", pady=(12, 0))

        # Application Settings
        app_card = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)
        app_card.pack(fill="x", pady=(12, 0))
        ctk.CTkLabel(app_card, text="\U0001F4F1 Application Settings", font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT).pack(anchor="w", padx=16, pady=(14, 4))
        for label, value in [("App Name", config.APP_NAME), ("Version", config.APP_VERSION),
                              ("Tagline", config.APP_TAGLINE), ("Theme Mode", current_mode)]:
            row = ctk.CTkFrame(app_card, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=2)
            ctk.CTkLabel(row, text=label, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, width=100,
                         anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=str(value), font=dt.FONT_SMALL, text_color=dt.TEXT).pack(side="left")
        ctk.CTkLabel(app_card, text="", height=10).pack()

    def _backup_database(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".db", filetypes=[("SQLite Database", "*.db")],
            initialfile="civicai_backup.db", title="Save Database Backup")
        if not path:
            return
        try:
            shutil.copy2(config.DATABASE_PATH, path)
            messagebox.showinfo("Backup Complete", f"Database backed up to:\n{path}")
        except OSError as e:
            messagebox.showerror("Backup Failed", str(e))

    # ==================================================================
    # 13) FOOTER
    # ==================================================================
    def _build_footer(self):
        wrap = dt.card(self, fg_color=dt.CARD_ALT, border_color=dt.BORDER, radius=0)
        wrap.pack(fill="x", side="bottom")
        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(row, text=f"{config.APP_NAME} v{config.APP_VERSION}  \u00b7  Admin Command Center",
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


class _NotificationPopup(ctk.CTkToplevel):
    def __init__(self, master, anchor_widget, items):
        super().__init__(master)
        self.overrideredirect(True)
        self.configure(fg_color=dt.CARD)
        x = anchor_widget.winfo_rootx() - 260
        y = anchor_widget.winfo_rooty() + 46
        self.geometry(f"320x260+{x}+{y}")
        self.attributes("-topmost", True)

        frame = dt.card(self, fg_color=dt.CARD, border_color=dt.BORDER)
        frame.pack(fill="both", expand=True, padx=2, pady=2)
        ctk.CTkLabel(frame, text="Notifications", font=dt.FONT_BODY_BOLD, text_color=dt.TEXT).pack(
            anchor="w", padx=14, pady=(12, 6))

        scroll = ctk.CTkScrollableFrame(frame, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        for color, text in items:
            row = ctk.CTkFrame(scroll, fg_color=dt.CARD_ALT, corner_radius=dt.RADIUS_SM)
            row.pack(fill="x", pady=4)
            ctk.CTkLabel(row, text=text, font=dt.FONT_SMALL, text_color=dt.TEXT, wraplength=270,
                         justify="left").pack(anchor="w", padx=10, pady=8)

        self.bind("<FocusOut>", lambda _e: self.destroy())
        self.after(100, lambda: self.focus_force())
