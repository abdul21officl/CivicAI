"""
citizen_dashboard.py
----------------------
Main working area for logged-in citizens. Uses a CTkTabview so every
required module lives in its own tab:

  File Complaint | My Complaints | Suggestions | Schemes |
  Disaster Alerts | Events | Emergency Numbers | Offices | Hospitals |
  AI Chatbot

All heavy lifting (AI classification, DB writes) is delegated to the
models/ai packages - this file is purely presentation + event wiring.
"""

import os
import re
import shutil
import threading
import webbrowser
from datetime import datetime
from tkinter import filedialog, messagebox
from urllib.parse import quote_plus

import customtkinter as ctk

try:
    from tkintermapview import TkinterMapView
    TKINTERMAPVIEW_IMPORT_ERROR = None
except ImportError as _tkintermapview_import_error:
    # Package genuinely not installed / not on the Python path.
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
from gui import styles
from gui import dashboard_theme as dt
from models.complaint import Complaint
from models.suggestion import Suggestion
from models.office import GovernmentOffice
from models.hospital import GovernmentHospital
from database.db_manager import get_db
from utils.email_service import (
    send_complaint_confirmation_email, send_admin_complaint_notification_email,
    send_admin_suggestion_notification_email,
)
from utils.validators import validate_complaint_form
from utils.weather_service import fetch_live_palani_weather
from utils.location_service import request_location_permission
from ai.chatbot import get_bot_response
from gui.theme_settings_widget import build_theme_settings_card


class CitizenDashboard(ctk.CTkFrame):
    def __init__(self, master, user, on_logout, location_permission_granted=False):
        super().__init__(master, fg_color=config.BG_COLOR)
        self.user = user
        self.on_logout = on_logout
        # Gates ONLY whether live weather auto-refreshes on the Disaster
        # Alert page below - it never changes the city (always Palani).
        self.location_permission_granted = location_permission_granted

        # Holds paths picked via file dialogs before the complaint is submitted.
        self._attachments = {"image": None, "video": None, "pdf": None, "document": None, "voice": None}
        # UI-only state for the optional photo picker on the Suggestions page.
        self._suggestion_image_path = None

        self._build_topbar()
        self._build_tabs()

    # ------------------------------------------------------------------
    def _build_topbar(self):
        # NOTE: only the Citizen Dashboard's own header is restyled here
        # (dark-blue glassmorphism). config.py's global palette used by
        # every other screen is untouched, and self.on_logout is wired
        # exactly as before - nothing about the logout/auth flow changes.
        self.configure(fg_color=dt.BG)

        bar = ctk.CTkFrame(self, height=72, fg_color=dt.CARD, corner_radius=0,
                            border_width=0)
        bar.pack(fill="x", side="top")
        bar.pack_propagate(False)
        bar.grid_columnconfigure(0, weight=1)
        bar.grid_columnconfigure(1, weight=1)
        bar.grid_columnconfigure(2, weight=1)
        bar.grid_rowconfigure(0, weight=1)

        # Decorative glow line under the header - place() here is purely
        # a decorative background accent, not layout.
        glow = ctk.CTkFrame(self, height=2, fg_color=dt.ACCENT, corner_radius=0)
        glow.pack(fill="x", side="top")

        # -- Left: logo / brand --
        left = ctk.CTkFrame(bar, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=(20, 0))
        ctk.CTkLabel(left, text="\u2699\uFE0F", font=dt.FONT_ICON_LG,
                     text_color=dt.ACCENT).pack(side="left", padx=(0, 8))
        brand_col = ctk.CTkFrame(left, fg_color="transparent")
        brand_col.pack(side="left")
        ctk.CTkLabel(brand_col, text=config.APP_NAME, font=dt.FONT_H1,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(brand_col, text="Smart Governance Platform", font=dt.FONT_SMALL,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w")

        # -- Center: current page --
        ctk.CTkLabel(bar, text="Citizen Dashboard", font=dt.FONT_H2,
                     text_color=dt.TEXT).grid(row=0, column=1, sticky="n", pady=(24, 0))

        # -- Right: notifications, profile, settings, logout --
        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.grid(row=0, column=2, sticky="e", padx=(0, 20))

        bell_btn = ctk.CTkButton(
            right, text=styles.icon("bell"), width=40, height=40, corner_radius=20,
            fg_color=dt.CARD_ALT, hover_color=dt.CARD_HOVER, text_color=dt.TEXT,
            font=(dt.FONT_FAMILY, 15),
            command=lambda: styles.show_toast(
                self, "You're all caught up! No new notifications.",
                kind="info", title="Notifications"),
        )
        bell_btn.pack(side="left", padx=(0, 10))

        initials = "".join(w[0] for w in (self.user.full_name or "C").split()[:2]).upper() or "C"
        avatar_lbl = ctk.CTkLabel(right, text="", image=dt.initials_avatar(initials, size=38, bg=dt.PRIMARY))
        avatar_lbl.pack(side="left", padx=(0, 8))

        name_col = ctk.CTkFrame(right, fg_color="transparent")
        name_col.pack(side="left", padx=(0, 10))
        ctk.CTkLabel(name_col, text=self.user.full_name, font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(name_col, text=self.user.user_id, font=dt.FONT_SMALL,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w")

        settings_btn = ctk.CTkButton(
            right, text=styles.icon("settings"), width=40, height=40, corner_radius=20,
            fg_color=dt.CARD_ALT, hover_color=dt.CARD_HOVER, text_color=dt.TEXT,
            font=(dt.FONT_FAMILY, 15),
            command=lambda: self.tabview.set("Settings"),
        )
        settings_btn.pack(side="left", padx=(0, 10))

        # Logout - identical callback wiring to the original header.
        ctk.CTkButton(right, text=f"{styles.icon('logout')}  Logout", width=110, height=40,
                      corner_radius=20, fg_color=dt.DANGER, hover_color="#C0392B",
                      font=dt.FONT_BUTTON, command=self.on_logout).pack(side="left")

    def _build_tabs(self):
        self.tabview = ctk.CTkTabview(
            self, fg_color=dt.BG,
            segmented_button_fg_color=dt.CARD,
            segmented_button_selected_color=dt.PRIMARY,
            segmented_button_selected_hover_color=dt.PRIMARY_DARK,
            segmented_button_unselected_color=dt.CARD,
            segmented_button_unselected_hover_color=dt.CARD_HOVER,
            text_color=dt.TEXT_MUTED,
            text_color_disabled=dt.TEXT_FAINT,
            command=self._on_tab_changed,
        )
        self.tabview.pack(fill="both", expand=True, padx=14, pady=14)

        tabs = ["Dashboard", "File Complaint", "My Complaints", "Suggestions", "Government Schemes",
                "Disaster Alerts", "Government Events", "Emergency Numbers",
                "Nearby Offices", "Nearby Hospitals", "AI Chatbot", "Settings"]
        for t in tabs:
            self.tabview.add(t)

        self._build_dashboard_home_tab(self.tabview.tab("Dashboard"))
        self._build_file_complaint_tab(self.tabview.tab("File Complaint"))
        self._build_my_complaints_tab(self.tabview.tab("My Complaints"))
        self._build_suggestions_tab(self.tabview.tab("Suggestions"))
        self._build_schemes_tab(self.tabview.tab("Government Schemes"))
        self._build_disaster_tab(self.tabview.tab("Disaster Alerts"))
        self._build_events_tab(self.tabview.tab("Government Events"))
        self._build_emergency_tab(self.tabview.tab("Emergency Numbers"))
        self._build_offices_tab(self.tabview.tab("Nearby Offices"))
        self._build_hospitals_tab(self.tabview.tab("Nearby Hospitals"))
        self._build_chatbot_tab(self.tabview.tab("AI Chatbot"))
        self._build_settings_tab(self.tabview.tab("Settings"))

        # Land on the new premium Dashboard home tab first.
        self.tabview.set("Dashboard")
        self._schedule_disaster_refresh()

    # ------------------------------------------------------------------
    # TAB: FILE COMPLAINT
    # ------------------------------------------------------------------
    def _build_file_complaint_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)

        # ---- Premium page header (same language as Suggestions / Disaster) ----
        self._page_header(scroll, "\U0001F4DD", "File Complaint",
                           "Report civic issues with AI-powered complaint analysis.")

        # ---- One centered glass card holds the entire form -------------------
        outer = ctk.CTkFrame(scroll, fg_color="transparent")
        outer.pack(fill="x", pady=(0, 22))
        outer.grid_columnconfigure(0, weight=1)

        card = dt.card(outer, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER)
        card.grid(row=0, column=0, sticky="ew", padx=(0, 0))
        dt.fade_in(card)

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=26, pady=24)

        # ---- Description (moved to the top) -----------------------------
        desc_head = ctk.CTkFrame(inner, fg_color="transparent")
        desc_head.pack(fill="x")
        ctk.CTkLabel(desc_head, text="Description", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(side="left")

        desc_wrap = ctk.CTkFrame(inner, fg_color="transparent")
        desc_wrap.pack(fill="x", pady=(6, 18))
        self.description_box = ctk.CTkTextbox(
            desc_wrap, height=140, corner_radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT,
            border_width=1, border_color=dt.BORDER, text_color=dt.TEXT,
            font=dt.FONT_BODY, wrap="word")
        self.description_box.pack(fill="x")

        desc_placeholder = ctk.CTkLabel(
            desc_wrap, text="Describe the issue in detail...", font=dt.FONT_BODY,
            text_color=dt.TEXT_FAINT, fg_color="transparent")
        desc_placeholder.place(x=14, y=10)

        def _toggle_desc_placeholder(_event=None):
            if self.description_box.get("1.0", "end-1c").strip():
                desc_placeholder.place_forget()
            else:
                desc_placeholder.place(x=14, y=10)

        def _on_desc_focus_in(_event=None):
            desc_placeholder.place_forget()
            self.description_box.configure(border_color=dt.GLOW_BORDER)

        def _on_desc_focus_out(_event=None):
            _toggle_desc_placeholder()
            self.description_box.configure(border_color=dt.BORDER)

        self.description_box.bind("<KeyRelease>", _toggle_desc_placeholder)
        self.description_box.bind("<FocusIn>", _on_desc_focus_in)
        self.description_box.bind("<FocusOut>", _on_desc_focus_out)

        # ---- Complaint category (modern dropdown, Suggestions-page style) --
        ctk.CTkLabel(inner, text="Complaint Category", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(0, 6))
        self.category_dropdown = dt.combo_box(
            inner, values=[self._AUTO_DETECT_LABEL] + config.COMPLAINT_CATEGORIES,
            width=320, height=40, corner_radius=dt.RADIUS_SM)
        self.category_dropdown.set(self._AUTO_DETECT_LABEL)
        self.category_dropdown.pack(anchor="w", pady=(0, 18))

        # ---- AI info box -----------------------------------------------
        ai_box = dt.card(inner, radius=dt.RADIUS_SM, fg_color=dt.ACCENT_SOFT, border_color=dt.BORDER)
        ai_box.pack(fill="x", pady=(0, 20))
        ai_row = ctk.CTkFrame(ai_box, fg_color="transparent")
        ai_row.pack(fill="x", padx=16, pady=12)
        ctk.CTkLabel(ai_row, text="\U0001F916", font=(dt.FONT_FAMILY, 18)).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(ai_row, text="AI will automatically classify the complaint if \"Auto Detect\" is selected.",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, anchor="w",
                     justify="left", wraplength=760).pack(side="left", fill="x", expand=True)

        # ---- Address section (responsive grid) --------------------------
        dt.section_title(inner, "Address Details").pack(anchor="w", pady=(0, 12))

        ctk.CTkLabel(inner, text="Full Address (Required)", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(0, 6))
        self.address_entry = ctk.CTkEntry(
            inner, height=42, corner_radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT,
            border_color=dt.BORDER, text_color=dt.TEXT, font=dt.FONT_BODY,
            placeholder_text="House/Door No., Street, Area, City")
        self.address_entry.pack(fill="x", pady=(0, 14))
        self._bind_focus_glow(self.address_entry)

        addr_grid = ctk.CTkFrame(inner, fg_color="transparent")
        addr_grid.pack(fill="x", pady=(0, 20))
        addr_grid.grid_columnconfigure(0, weight=2)
        addr_grid.grid_columnconfigure(1, weight=1)

        landmark_col = ctk.CTkFrame(addr_grid, fg_color="transparent")
        landmark_col.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        ctk.CTkLabel(landmark_col, text="Landmark (Optional)", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(0, 6))
        self.landmark_entry = ctk.CTkEntry(
            landmark_col, height=40, corner_radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT,
            border_color=dt.BORDER, text_color=dt.TEXT, font=dt.FONT_BODY,
            placeholder_text="Nearby landmark")
        self.landmark_entry.pack(fill="x")
        self._bind_focus_glow(self.landmark_entry)

        pincode_col = ctk.CTkFrame(addr_grid, fg_color="transparent")
        pincode_col.grid(row=0, column=1, sticky="ew")
        ctk.CTkLabel(pincode_col, text="Pincode (Optional)", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(0, 6))
        self.pincode_entry = ctk.CTkEntry(
            pincode_col, height=40, corner_radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT,
            border_color=dt.BORDER, text_color=dt.TEXT, font=dt.FONT_BODY,
            placeholder_text="6-digit PIN")
        self.pincode_entry.pack(fill="x")
        self._bind_focus_glow(self.pincode_entry)

        # ---- Upload section (modern glowing cards) -----------------------
        dt.section_title(inner, "Attachments",
                          "Add supporting evidence to help resolve the issue faster.").pack(
            anchor="w", pady=(0, 12))

        upload_grid = ctk.CTkFrame(inner, fg_color="transparent")
        upload_grid.pack(fill="x", pady=(0, 16))
        for col in range(3):
            upload_grid.grid_columnconfigure(col, weight=1)

        upload_specs = [
            ("\U0001F4F7", "Image", "JPG or PNG photo of the issue", "image",
             [("Image files", "*.jpg *.jpeg *.png")]),
            ("\U0001F3A5", "Video", "Short video clip as evidence", "video",
             [("Video files", "*.mp4 *.avi *.mov")]),
            ("\U0001F4C4", "PDF", "Attach a PDF document", "pdf",
             [("PDF files", "*.pdf")]),
            ("\U0001F4C1", "Document", "Word or text document", "document",
             [("Documents", "*.doc *.docx *.txt")]),
            ("\U0001F3A4", "Voice", "Record or attach a voice note", "voice",
             [("Audio files", "*.mp3 *.wav *.m4a")]),
            ("\U0001F4CD", "Live Location", "Coming Soon", None, None),
        ]

        for i, (icon, title, desc, kind, filetypes) in enumerate(upload_specs):
            row, col = divmod(i, 3)
            disabled = kind is None
            self._build_upload_card(upload_grid, icon, title, desc, kind, filetypes,
                                     disabled=disabled).grid(
                row=row, column=col, sticky="nsew", padx=6, pady=6)

        # ---- Attached files list -----------------------------------------
        dt.section_title(inner, "Attached Files").pack(anchor="w", pady=(6, 10))
        self.attachments_list_frame = ctk.CTkFrame(inner, fg_color="transparent")
        self.attachments_list_frame.pack(fill="x", pady=(0, 20))
        self.attachment_status_label = None  # kept only so legacy references never crash
        self._refresh_attachment_status()

        # ---- Submit button -------------------------------------------------
        self.submit_button = dt.solid_button(
            inner, "Submit Complaint (Run AI Analysis)", command=self._on_submit_clicked,
            icon_text="\U0001F680", height=50, corner_radius=25)
        self.submit_button.configure(font=dt.FONT_BUTTON)
        self.submit_button.pack(fill="x", pady=(4, 0))
        dt.bind_hover(self.submit_button, base_border=dt.PRIMARY, hover_border=dt.PRIMARY_DARK)

        # ---- AI result preview ---------------------------------------------
        self.ai_result_card = dt.card(scroll, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER)
        self.ai_result_card.pack(fill="x", pady=10)
        self.ai_result_label = ctk.CTkLabel(
            self.ai_result_card, text="AI analysis results will appear here after you submit a complaint.",
            font=dt.FONT_BODY, text_color=dt.TEXT_MUTED, justify="left", wraplength=900)
        self.ai_result_label.pack(anchor="w", padx=18, pady=18)

    _AUTO_DETECT_LABEL = "Auto Detect (AI Recommended)"

    def _bind_focus_glow(self, entry):
        """Soft blue glow on an entry's border while it has focus - purely
        visual, never touches the entry's value or validation."""
        entry.bind("<FocusIn>", lambda e: entry.configure(border_color=dt.GLOW_BORDER))
        entry.bind("<FocusOut>", lambda e: entry.configure(border_color=dt.BORDER))

    def _build_upload_card(self, parent, icon, title, desc, kind, filetypes, disabled=False):
        card = dt.card(parent, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=14, pady=16)

        icon_color = dt.TEXT_FAINT if disabled else dt.ACCENT
        ctk.CTkLabel(inner, text=icon, font=(dt.FONT_FAMILY, 28), text_color=icon_color,
                     fg_color=dt.ACCENT_SOFT, corner_radius=dt.RADIUS_SM,
                     width=52, height=52).pack(pady=(0, 10))
        ctk.CTkLabel(inner, text=title, font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT_FAINT if disabled else dt.TEXT).pack()
        ctk.CTkLabel(inner, text=desc, font=dt.FONT_SMALL,
                     text_color=dt.TEXT_FAINT, wraplength=160, justify="center").pack(pady=(2, 0))

        if disabled:
            ctk.CTkLabel(inner, text="Coming Soon", font=dt.FONT_SMALL_BOLD, text_color="white",
                         fg_color=dt.TEXT_FAINT, corner_radius=dt.RADIUS_PILL).pack(pady=(10, 0))
            return card

        def pick_file(_event=None):
            path = filedialog.askopenfilename(
                title=f"Select {title}", filetypes=filetypes + [("All files", "*.*")])
            if path:
                self._attachments[kind] = path
                self._refresh_attachment_status()

        for widget in (card, inner) + tuple(inner.winfo_children()):
            widget.bind("<Button-1>", pick_file)
            widget.configure(cursor="hand2") if hasattr(widget, "configure") else None

        dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT)
        return card

    def _refresh_attachment_status(self):
        """Redraws the 'Attached Files' list: icon + filename + size + a
        remove button per attached file. Falls back to a friendly empty
        state when nothing has been picked yet."""
        for widget in self.attachments_list_frame.winfo_children():
            widget.destroy()

        attached_kinds = [k for k, v in self._attachments.items() if v]
        if not attached_kinds:
            ctk.CTkLabel(self.attachments_list_frame, text="No files attached yet.",
                         font=dt.FONT_SMALL, text_color=dt.TEXT_FAINT).pack(anchor="w")
            return

        icon_map = {"image": "\U0001F4F7", "video": "\U0001F3A5", "pdf": "\U0001F4C4",
                    "document": "\U0001F4C1", "voice": "\U0001F3A4"}

        for kind in attached_kinds:
            path = self._attachments[kind]
            row = dt.card(self.attachments_list_frame, radius=dt.RADIUS_SM,
                           fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            row.pack(fill="x", pady=4)
            dt.bind_hover(row, base_border=dt.BORDER, hover_border=dt.ACCENT)

            content = ctk.CTkFrame(row, fg_color="transparent")
            content.pack(fill="x", padx=14, pady=10)
            ctk.CTkLabel(content, text=icon_map.get(kind, "\U0001F4CE"),
                         font=(dt.FONT_FAMILY, 18)).pack(side="left", padx=(0, 10))

            text_col = ctk.CTkFrame(content, fg_color="transparent")
            text_col.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(text_col, text=os.path.basename(path), font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT, anchor="w").pack(anchor="w")
            ctk.CTkLabel(text_col, text=f"\u2705 {self._format_file_size(path)}",
                         font=dt.FONT_SMALL, text_color=dt.TEXT_FAINT, anchor="w").pack(anchor="w")

            def remove(k=kind):
                self._attachments[k] = None
                self._refresh_attachment_status()

            ctk.CTkButton(content, text="\u2715", width=30, height=30, corner_radius=15,
                          fg_color="transparent", hover_color=dt.DANGER, text_color=dt.TEXT_MUTED,
                          command=remove).pack(side="right")

    @staticmethod
    def _format_file_size(path):
        try:
            size = os.path.getsize(path)
        except OSError:
            return "unknown size"
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024:
                return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    def _copy_to_uploads(self, kind, src_path):
        """Copy a picked file into the project's uploads/ folder and return the new path."""
        if not src_path:
            return None
        dest_dir = config.UPLOAD_SUBDIRS.get(kind, config.UPLOADS_DIR)
        filename = f"{self.user.user_id}_{os.path.basename(src_path)}"
        dest_path = os.path.join(dest_dir, filename)
        try:
            shutil.copy(src_path, dest_path)
            return dest_path
        except Exception as e:
            print(f"[FILE COPY ERROR] {e}")
            return src_path  # fall back to original path

    def _on_submit_clicked(self):
        """Small visual 'loading' state on the submit button while the
        (unchanged, synchronous) submission logic runs."""
        self._submitting = True
        self._submit_dots = 0
        self.submit_button.configure(state="disabled")
        self._animate_submit_button()
        self.after(200, self._submit_complaint)

    def _animate_submit_button(self):
        if not getattr(self, "_submitting", False):
            return
        self._submit_dots = (self._submit_dots + 1) % 4
        self.submit_button.configure(text="\U0001F680  Submitting" + "." * self._submit_dots)
        self.after(220, self._animate_submit_button)

    def _reset_submit_button(self):
        self._submitting = False
        self.submit_button.configure(
            state="normal", text="\U0001F680  Submit Complaint (Run AI Analysis)")

    def _submit_complaint(self):
        description = self.description_box.get("1.0", "end").strip()
        full_address = self.address_entry.get().strip()
        landmark = self.landmark_entry.get().strip()
        pincode = self.pincode_entry.get().strip()

        is_valid, errors = validate_complaint_form(
            {"description": description, "full_address": full_address, "pincode": pincode}
        )
        if not is_valid:
            self._reset_submit_button()
            messagebox.showwarning("Missing / Invalid Details", "\n".join(errors))
            return

        manual_category = self.category_dropdown.get()
        manual_category = None if manual_category == self._AUTO_DETECT_LABEL else manual_category

        image_path = self._copy_to_uploads("image", self._attachments["image"])
        video_path = self._copy_to_uploads("video", self._attachments["video"])
        pdf_path = self._copy_to_uploads("pdf", self._attachments["pdf"])
        document_path = self._copy_to_uploads("document", self._attachments["document"])
        voice_path = self._copy_to_uploads("voice", self._attachments["voice"])

        try:
            complaint = Complaint.file_new(
                user_id=self.user.user_id, description=description, manual_category=manual_category,
                image_path=image_path, video_path=video_path, pdf_path=pdf_path,
                document_path=document_path, voice_path=voice_path,
                full_address=full_address, landmark=landmark or None, pincode=pincode or None,
            )
        except Exception as e:
            self._reset_submit_button()
            messagebox.showerror("Error", f"Could not file complaint: {e}")
            return

        # The complaint is already saved successfully at this point.
        # Notifying the citizen and the admin by email is a best-effort
        # side effect: send_email() never raises (see utils/email_service.py),
        # but this is wrapped in its own try/except anyway so the app can
        # never crash here even if something unexpected goes wrong while
        # building the notification (e.g. attaching an uploaded file).
        try:
            send_complaint_confirmation_email(self.user.email, self.user.full_name,
                                               complaint.complaint_id, complaint.category)
            send_admin_complaint_notification_email(self.user.full_name, complaint)
        except Exception as e:
            print(f"[EMAIL ERROR] Could not notify about complaint: {e}")

        result_text = (
            f"Complaint ID: {complaint.complaint_id}\n"
            f"AI Detected Category: {complaint.category}\n"
            f"AI Generated Title: {complaint.ai_title}\n"
            f"AI Summary: {complaint.ai_summary}\n"
            f"Full Address: {complaint.full_address}"
            + (f"\nLandmark: {complaint.landmark}" if complaint.landmark else "")
            + (f"\nPincode: {complaint.pincode}" if complaint.pincode else "")
            + f"\nSeverity: {complaint.severity}   |   Priority: {complaint.priority}\n"
            f"Recommended Department: {complaint.department}\n"
            f"AI Trust Check: {complaint.fake_check_label} "
            f"(advisory only - officer makes the final decision)"
        )
        self.ai_result_label.configure(text=result_text)

        self._reset_submit_button()
        messagebox.showinfo("Complaint Registered",
                             f"Your complaint has been registered.\nComplaint ID: {complaint.complaint_id}")

        # Reset form
        self.description_box.delete("1.0", "end")
        self.category_dropdown.set(self._AUTO_DETECT_LABEL)
        self.address_entry.delete(0, "end")
        self.landmark_entry.delete(0, "end")
        self.pincode_entry.delete(0, "end")
        self._attachments = {k: None for k in self._attachments}
        self._refresh_attachment_status()
        self._refresh_my_complaints()


    # ------------------------------------------------------------------
    # TAB: MY COMPLAINTS
    # ------------------------------------------------------------------
    def _build_my_complaints_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)

        # ---- Premium page header -----------------------------------------
        header = self._page_header(scroll, "\U0001F4CB", "My Complaints",
                                    "Track all your submitted complaints in one place.")
        dt.ghost_button(header, "Refresh", command=self._refresh_my_complaints,
                         icon_text="\U0001F504", width=120).pack(side="right")

        # ---- Summary cards --------------------------------------------------
        self.my_complaints_stats_row = ctk.CTkFrame(scroll, fg_color="transparent")
        self.my_complaints_stats_row.pack(fill="x", pady=(0, 18))
        for col in range(4):
            self.my_complaints_stats_row.grid_columnconfigure(col, weight=1)

        # ---- Search + status filter chips -----------------------------------
        toolbar = dt.card(scroll, radius=dt.RADIUS_SM, fg_color=dt.CARD, border_color=dt.BORDER)
        toolbar.pack(fill="x", pady=(0, 18))
        toolbar_inner = ctk.CTkFrame(toolbar, fg_color="transparent")
        toolbar_inner.pack(fill="x", padx=18, pady=16)

        search_row = ctk.CTkFrame(toolbar_inner, fg_color="transparent")
        search_row.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(search_row, text="\U0001F50D", font=(dt.FONT_FAMILY, 15),
                     text_color=dt.TEXT_FAINT).pack(side="left", padx=(4, 8))
        self.my_complaints_search_entry = ctk.CTkEntry(
            search_row, height=38, corner_radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT,
            border_color=dt.BORDER, text_color=dt.TEXT, font=dt.FONT_BODY,
            placeholder_text="Search by title, complaint ID, or category...")
        self.my_complaints_search_entry.pack(side="left", fill="x", expand=True)
        self.my_complaints_search_entry.bind("<KeyRelease>", lambda e: self._apply_my_complaints_filters())
        self.my_complaints_search_entry.bind(
            "<FocusIn>", lambda e: self.my_complaints_search_entry.configure(border_color=dt.GLOW_BORDER))
        self.my_complaints_search_entry.bind(
            "<FocusOut>", lambda e: self.my_complaints_search_entry.configure(border_color=dt.BORDER))

        chip_row = ctk.CTkFrame(toolbar_inner, fg_color="transparent")
        chip_row.pack(fill="x")
        self._my_complaints_status_filter = "All"
        self._my_complaints_chip_buttons = {}
        for label in ("All", "Pending", "In Progress", "Resolved", "Rejected"):
            chip = dt.ghost_button(chip_row, label, width=110, height=32,
                                    command=lambda lbl=label: self._set_my_complaints_filter(lbl))
            chip.pack(side="left", padx=(0, 8))
            self._my_complaints_chip_buttons[label] = chip

        # ---- Complaint cards list --------------------------------------------
        self.my_complaints_scroll = ctk.CTkFrame(scroll, fg_color="transparent")
        self.my_complaints_scroll.pack(fill="both", expand=True)

        self._my_complaints_cache = []
        self._refresh_my_complaints()
        self._style_my_complaints_chips()

    def _set_my_complaints_filter(self, label):
        """Client-side status bucket filter for the chip row - purely a
        display-time grouping of the statuses already loaded by
        Complaint.list_for_user(); never re-queries or renames a status."""
        self._my_complaints_status_filter = label
        self._style_my_complaints_chips()
        self._apply_my_complaints_filters()

    def _style_my_complaints_chips(self):
        for label, chip in self._my_complaints_chip_buttons.items():
            active = label == self._my_complaints_status_filter
            chip.configure(
                fg_color=dt.PRIMARY if active else "transparent",
                text_color="white" if active else dt.ACCENT,
                border_color=dt.PRIMARY if active else dt.BORDER_STRONG,
            )

    @staticmethod
    def _my_complaints_bucket(status):
        """Maps a raw DB status onto the four filter-chip buckets. Display
        only - the badge on each card still shows the real status text."""
        if status in ("Received", "Verified", "Assigned"):
            return "Pending"
        if status == "In Progress":
            return "In Progress"
        if status == "Completed":
            return "Resolved"
        if status == "Rejected":
            return "Rejected"
        return "Pending"

    def _apply_my_complaints_filters(self):
        query = self.my_complaints_search_entry.get().strip().lower()
        bucket = self._my_complaints_status_filter

        filtered = []
        for c in self._my_complaints_cache:
            if bucket != "All" and self._my_complaints_bucket(c["status"]) != bucket:
                continue
            if query:
                haystack = " ".join(str(c.get(f, "") or "") for f in
                                     ("ai_title", "complaint_id", "category", "description")).lower()
                if query not in haystack:
                    continue
            filtered.append(c)

        self._render_my_complaints_cards(filtered)

    def _refresh_my_complaints(self):
        complaints = Complaint.list_for_user(self.user.user_id)
        self._my_complaints_cache = complaints

        # -- summary cards --
        for widget in self.my_complaints_stats_row.winfo_children():
            widget.destroy()
        total = len(complaints)
        pending = sum(1 for c in complaints if self._my_complaints_bucket(c["status"]) == "Pending")
        in_progress = sum(1 for c in complaints if self._my_complaints_bucket(c["status"]) == "In Progress")
        resolved = sum(1 for c in complaints if self._my_complaints_bucket(c["status"]) == "Resolved")
        stats = [
            ("\U0001F4CB", "Total Complaints", total, dt.ACCENT),
            ("\u23F3", "Pending", pending, dt.WARNING),
            ("\U0001F6E0", "In Progress", in_progress, "#FB923C"),
            ("\u2705", "Resolved", resolved, dt.SUCCESS),
        ]
        for i, (icon, label, value, color) in enumerate(stats):
            dt.stat_mini_card(self.my_complaints_stats_row, icon, label, value, color=color).grid(
                row=0, column=i, sticky="nsew", padx=6)

        self._apply_my_complaints_filters()

    def _render_my_complaints_cards(self, complaints):
        for widget in self.my_complaints_scroll.winfo_children():
            widget.destroy()

        if not complaints:
            if not self._my_complaints_cache:
                self._render_empty_state(
                    self.my_complaints_scroll, "\U0001F4ED", "No Complaints Yet",
                    "You haven't filed any complaints yet. Once you do, they'll show up here "
                    "with live AI-powered status tracking.",
                    buttons=[("File a Complaint",
                              lambda: self.tabview.set("File Complaint"), "solid")])
            else:
                self._render_empty_state(
                    self.my_complaints_scroll, "\U0001F50D", "No Matching Complaints",
                    "Try a different search term or choose another status filter.")
            return

        priority_colors = {"Low": dt.SUCCESS, "Medium": dt.WARNING,
                            "High": "#FB923C", "Urgent": dt.DANGER}

        for c in complaints:
            card = dt.card(self.my_complaints_scroll, radius=dt.RADIUS, fg_color=dt.CARD,
                            border_color=dt.BORDER)
            card.pack(fill="x", pady=8)
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT)
            dt.fade_in(card)

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="x", padx=20, pady=18)

            # -- title row: complaint title + status/priority badges --
            top = ctk.CTkFrame(inner, fg_color="transparent")
            top.pack(fill="x")
            title_col = ctk.CTkFrame(top, fg_color="transparent")
            title_col.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(title_col, text=c["ai_title"] or c["category"], font=dt.FONT_H2,
                         text_color=dt.TEXT, anchor="w").pack(anchor="w")
            ctk.CTkLabel(title_col, text=f"ID: {c['complaint_id']}", font=dt.FONT_SMALL,
                         text_color=dt.TEXT_FAINT, anchor="w").pack(anchor="w", pady=(2, 0))

            badge_col = ctk.CTkFrame(top, fg_color="transparent")
            badge_col.pack(side="right")
            ctk.CTkLabel(badge_col, text=f"  {c['status']}  ", font=dt.FONT_SMALL_BOLD,
                         text_color="white", fg_color=dt.status_color(c["status"]),
                         corner_radius=dt.RADIUS_PILL).pack(side="right", padx=(8, 0))
            ctk.CTkLabel(badge_col, text=f"  {c['priority']} Priority  ", font=dt.FONT_SMALL_BOLD,
                         text_color="white", fg_color=priority_colors.get(c["priority"], dt.TEXT_FAINT),
                         corner_radius=dt.RADIUS_PILL).pack(side="right")

            # -- meta chips: category / AI detected category / date --
            meta = ctk.CTkFrame(inner, fg_color="transparent")
            meta.pack(fill="x", pady=(10, 6))
            ctk.CTkLabel(meta, text=f"\U0001F3F7 {c['category']}", font=dt.FONT_SMALL,
                         text_color=dt.TEXT_MUTED).pack(side="left", padx=(0, 16))
            ctk.CTkLabel(meta, text=f"\U0001F916 AI Detected: {c['category']}", font=dt.FONT_SMALL,
                         text_color=dt.TEXT_MUTED).pack(side="left", padx=(0, 16))
            ctk.CTkLabel(meta, text=f"\U0001F4C5 {c['created_at']}", font=dt.FONT_SMALL,
                         text_color=dt.TEXT_MUTED).pack(side="left")

            # -- short description --
            desc_text = c["ai_summary"] or c["description"]
            ctk.CTkLabel(inner, text=desc_text, font=dt.FONT_BODY, text_color=dt.TEXT_MUTED,
                         wraplength=880, justify="left", anchor="w").pack(anchor="w", pady=(0, 10))

            # -- location + department --
            details = ctk.CTkFrame(inner, fg_color=dt.CARD_ALT, corner_radius=dt.RADIUS_SM)
            details.pack(fill="x", pady=(0, 14))
            details_inner = ctk.CTkFrame(details, fg_color="transparent")
            details_inner.pack(fill="x", padx=14, pady=10)

            if c.get("full_address"):
                location_text = f"\U0001F4CD {c['full_address']}"
                if c.get("landmark"):
                    location_text += f"  (Near {c['landmark']})"
                if c.get("pincode"):
                    location_text += f"  - {c['pincode']}"
                ctk.CTkLabel(details_inner, text=location_text, font=dt.FONT_SMALL,
                             text_color=dt.TEXT_MUTED, anchor="w", justify="left",
                             wraplength=860).pack(anchor="w")
            ctk.CTkLabel(details_inner, text=f"\U0001F3E2 Assigned Department: {c['department']}",
                         font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, anchor="w").pack(
                anchor="w", pady=(4, 0))

            # -- action buttons --
            actions = ctk.CTkFrame(inner, fg_color="transparent")
            actions.pack(fill="x")
            dt.solid_button(actions, "View Details", width=160, height=36,
                             icon_text="\U0001F441", command=lambda c=c: self._view_complaint_details(c)
                             ).pack(side="left", padx=(0, 10))
            dt.ghost_button(actions, "Track Status", width=160, height=36,
                             icon_text="\U0001F4CD", command=lambda c=c: self._track_complaint_status(c)
                             ).pack(side="left")

    def _view_complaint_details(self, c):
        """Read-only detail popup built entirely from the already-loaded
        complaint dict - no new database access."""
        lines = [
            f"Complaint ID: {c['complaint_id']}",
            f"Title: {c['ai_title'] or c['category']}",
            f"Category: {c['category']}",
            f"AI Detected Category: {c['category']}",
            f"Status: {c['status']}",
            f"Severity: {c['severity']}   |   Priority: {c['priority']}",
            f"Assigned Department: {c['department']}",
            f"Filed: {c['created_at']}",
        ]
        if c.get("full_address"):
            addr = c["full_address"]
            if c.get("landmark"):
                addr += f" (Near {c['landmark']})"
            if c.get("pincode"):
                addr += f" - {c['pincode']}"
            lines.append(f"Location: {addr}")
        lines.append("")
        lines.append(c["ai_summary"] or c["description"])
        messagebox.showinfo(f"Complaint {c['complaint_id']}", "\n".join(lines))

    def _track_complaint_status(self, c):
        """Simple visual status timeline built from the complaint's current
        status - display only, does not alter or re-fetch status."""
        stages = ["Received", "Verified", "In Progress", "Completed"]
        status = c["status"]
        if status == "Rejected":
            timeline = "Received -> Rejected\n\nThis complaint was reviewed and rejected by an officer."
        else:
            current_index = stages.index(status) if status in stages else 0
            marked = []
            for i, stage in enumerate(stages):
                marker = "\u2705" if i <= current_index else "\u26AA"
                marked.append(f"{marker} {stage}")
            timeline = "\n".join(marked)
        messagebox.showinfo(f"Track Status - {c['complaint_id']}", timeline)


    # ------------------------------------------------------------------
    # SHARED HELPERS - reusable across the redesigned Citizen pages
    # (Suggestions / Schemes / Events / Emergency / Offices / Hospitals)
    # ------------------------------------------------------------------
    def _page_header(self, parent, icon_text, title, subtitle, icon_color=None):
        """Premium page header used by every redesigned tab below:
        icon badge + title + subtitle, matching the Weather/Map/Disaster
        pages' design language."""
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", pady=(4, 18))
        ctk.CTkLabel(header, text=icon_text, font=dt.FONT_ICON_XL, text_color=icon_color or dt.ACCENT,
                     fg_color=dt.ACCENT_SOFT, corner_radius=dt.RADIUS_SM,
                     width=56, height=56).pack(side="left", padx=(0, 14))
        dt.section_title(header, title, subtitle).pack(side="left", fill="x", expand=True)
        return header

    def _render_empty_state(self, parent, icon_text, title, subtitle, buttons=None):
        """Centered glass-card empty state: large icon, white title, light
        muted subtitle, optional action button(s). Always used instead of a
        single plain label so no page ever shows dark text on the dark
        dashboard background."""
        wrap = dt.card(parent, radius=dt.RADIUS, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        wrap.pack(fill="x", pady=10)
        inner = ctk.CTkFrame(wrap, fg_color="transparent")
        inner.pack(pady=48)
        ctk.CTkLabel(inner, text=icon_text, font=(dt.FONT_FAMILY, 48)).pack()
        ctk.CTkLabel(inner, text=title, font=dt.FONT_H1, text_color=dt.TEXT).pack(pady=(14, 4))
        ctk.CTkLabel(inner, text=subtitle, font=dt.FONT_BODY, text_color=dt.TEXT_MUTED,
                     wraplength=520, justify="center").pack()
        if buttons:
            btn_row = ctk.CTkFrame(inner, fg_color="transparent")
            btn_row.pack(pady=(18, 0))
            for label, command, kind in buttons:
                if kind == "solid":
                    dt.solid_button(btn_row, label, command=command, width=200).pack(side="left", padx=6)
                else:
                    dt.ghost_button(btn_row, label, command=command, width=150).pack(side="left", padx=6)
        return wrap

    def _call_number(self, number):
        """Best-effort 'tap to call' - opens the OS default handler for a
        tel: link. Never raises: on a desktop with no telephony handler
        this simply does nothing beyond the confirmation toast."""
        try:
            webbrowser.open(f"tel:{number}")
        except Exception:
            pass
        styles.show_toast(self, f"Dialing {number}...", kind="info", title="Call")

    def _copy_number(self, number):
        try:
            self.clipboard_clear()
            self.clipboard_append(number)
        except Exception:
            pass
        styles.show_toast(self, f"{number} copied to clipboard.", kind="success", title="Copied")

    def _open_map(self, name, address):
        query = f"{name} {address}".strip()
        try:
            webbrowser.open(f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}")
        except Exception:
            pass

    def _open_directions(self, name, address):
        query = f"{name} {address}".strip()
        try:
            webbrowser.open(f"https://www.google.com/maps/dir/?api=1&destination={quote_plus(query)}")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # TAB: SETTINGS
    # ------------------------------------------------------------------
    def _build_settings_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)

        self._page_header(scroll, "\u2699\uFE0F", "Settings",
                           "Personalize how CivicAI looks for you.")

        # Theme Mode - shared widget, reused (not duplicated) across every
        # dashboard's Settings tab/page. See gui/theme_settings_widget.py.
        build_theme_settings_card(scroll, self.master).pack(fill="x", pady=(0, 12))

    # ------------------------------------------------------------------
    # TAB: SUGGESTIONS
    # ------------------------------------------------------------------
    def _build_suggestions_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)

        self._page_header(scroll, "\U0001F4A1", "Citizen Suggestions",
                           "Share your ideas to improve your city and public services.")

        # -- Suggestion form (premium glass card) --------------------------
        form = dt.card(scroll, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER)
        form.pack(fill="x", pady=(0, 22))
        dt.fade_in(form)

        form_inner = ctk.CTkFrame(form, fg_color="transparent")
        form_inner.pack(fill="x", padx=24, pady=22)

        dt.section_title(form_inner, "Share a New Suggestion",
                          "Tell us what would make your neighborhood better.").pack(anchor="w", pady=(0, 16))

        ctk.CTkLabel(form_inner, text="Suggestion Category", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(0, 6))
        self.suggestion_type_dropdown = dt.combo_box(
            form_inner, values=config.SUGGESTION_TYPES, width=320, height=40,
            corner_radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER,
            button_color=dt.PRIMARY, button_hover_color=dt.PRIMARY_DARK,
            dropdown_fg_color=dt.CARD_ALT, text_color=dt.TEXT, font=dt.FONT_BODY)
        self.suggestion_type_dropdown.set(config.SUGGESTION_TYPES[0])
        self.suggestion_type_dropdown.pack(anchor="w", pady=(0, 14))

        ctk.CTkLabel(form_inner, text="Suggestion Title", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(0, 6))
        self.suggestion_title_entry = ctk.CTkEntry(
            form_inner, height=40, corner_radius=dt.RADIUS_SM,
            placeholder_text="e.g. Install a streetlight near the bus stop",
            fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT, font=dt.FONT_BODY)
        self.suggestion_title_entry.pack(fill="x", pady=(0, 14))

        desc_head = ctk.CTkFrame(form_inner, fg_color="transparent")
        desc_head.pack(fill="x")
        ctk.CTkLabel(desc_head, text="Description", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(side="left")
        self.suggestion_char_count_lbl = ctk.CTkLabel(desc_head, text="0 / 500", font=dt.FONT_SMALL,
                                                        text_color=dt.TEXT_FAINT)
        self.suggestion_char_count_lbl.pack(side="right")

        self.suggestion_desc_box = ctk.CTkTextbox(
            form_inner, height=110, corner_radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT,
            border_width=1, border_color=dt.BORDER, text_color=dt.TEXT, font=dt.FONT_BODY, wrap="word")
        self.suggestion_desc_box.pack(fill="x", pady=(6, 14))
        self.suggestion_desc_box.bind("<KeyRelease>", self._on_suggestion_desc_typed)

        ctk.CTkLabel(form_inner, text="Location / Landmark", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(0, 6))
        self.suggestion_location_entry = ctk.CTkEntry(
            form_inner, width=400, height=40, corner_radius=dt.RADIUS_SM,
            placeholder_text="Nearby landmark or area", fg_color=dt.CARD_ALT,
            border_color=dt.BORDER, text_color=dt.TEXT, font=dt.FONT_BODY)
        self.suggestion_location_entry.pack(anchor="w", pady=(0, 14))

        ctk.CTkLabel(form_inner, text="Photo (optional)", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(0, 6))
        img_row = ctk.CTkFrame(form_inner, fg_color="transparent")
        img_row.pack(anchor="w", pady=(0, 18))
        dt.ghost_button(img_row, "Upload Image", command=self._pick_suggestion_image,
                         icon_text="\U0001F4F7", width=170, height=38).pack(side="left")
        self.suggestion_image_lbl = ctk.CTkLabel(img_row, text="No file selected", font=dt.FONT_SMALL,
                                                   text_color=dt.TEXT_FAINT)
        self.suggestion_image_lbl.pack(side="left", padx=(12, 0))

        btn_row = ctk.CTkFrame(form_inner, fg_color="transparent")
        btn_row.pack(anchor="w")
        dt.solid_button(btn_row, "Submit Suggestion", command=self._submit_suggestion,
                         icon_text="\u2728", width=200).pack(side="left", padx=(0, 10))
        dt.ghost_button(btn_row, "Clear", command=self._clear_suggestion_form, width=110).pack(side="left")

        # -- Submitted suggestions ------------------------------------------
        dt.section_title(scroll, "Submitted Suggestions",
                          "Top ideas from citizens in your community.").pack(anchor="w", pady=(6, 14))
        self.suggestions_list_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.suggestions_list_frame.pack(fill="both", expand=True)
        self._refresh_suggestions()

    def _on_suggestion_desc_typed(self, _event=None):
        try:
            count = len(self.suggestion_desc_box.get("1.0", "end-1c"))
            self.suggestion_char_count_lbl.configure(
                text=f"{count} / 500", text_color=dt.WARNING if count > 500 else dt.TEXT_FAINT)
        except Exception:
            pass

    def _pick_suggestion_image(self):
        path = filedialog.askopenfilename(
            title="Select an image",
            filetypes=[("Image files", "*.jpg *.jpeg *.png *.webp"), ("All files", "*.*")])
        if path:
            self._suggestion_image_path = path
            self.suggestion_image_lbl.configure(text=os.path.basename(path), text_color=dt.TEXT)

    def _clear_suggestion_form(self):
        self.suggestion_title_entry.delete(0, "end")
        self.suggestion_location_entry.delete(0, "end")
        self.suggestion_desc_box.delete("1.0", "end")
        self.suggestion_type_dropdown.set(config.SUGGESTION_TYPES[0])
        self._suggestion_image_path = None
        self.suggestion_image_lbl.configure(text="No file selected", text_color=dt.TEXT_FAINT)
        self._on_suggestion_desc_typed()

    def _submit_suggestion(self):
        s_type = self.suggestion_type_dropdown.get()
        title = self.suggestion_title_entry.get().strip()
        location = self.suggestion_location_entry.get().strip()
        description = self.suggestion_desc_box.get("1.0", "end").strip()

        if not location or not description:
            messagebox.showwarning("Missing Details", "Please provide both location and description.")
            return

        # The suggestion title has no dedicated database column, so it is
        # folded into the stored description (unchanged backend signature/
        # schema) rather than dropped on the floor.
        full_description = f"{title}\n\n{description}" if title else description

        suggestion = Suggestion.submit(self.user.user_id, s_type, full_description, location)

        # Suggestion is already saved successfully at this point. Notifying
        # the admin by email is a best-effort side effect: send_email()
        # never raises (see utils/email_service.py), but this is wrapped in
        # its own try/except anyway so the app can never crash here even if
        # something unexpected goes wrong while building the notification.
        try:
            send_admin_suggestion_notification_email(
                self.user.full_name, self.user.user_id, full_description,
                attachments=[getattr(self, "_suggestion_image_path", None)])
        except Exception as e:
            print(f"[EMAIL ERROR] Could not notify admin about suggestion: {e}")

        if suggestion.merged_into:
            messagebox.showinfo("Suggestion Submitted",
                                 "A similar suggestion already exists nearby - your input has been "
                                 "merged in as additional support for it!")
        else:
            messagebox.showinfo("Suggestion Submitted", "Thank you! Your suggestion has been recorded.")

        self._clear_suggestion_form()
        self._refresh_suggestions()

    def _refresh_suggestions(self):
        for widget in self.suggestions_list_frame.winfo_children():
            widget.destroy()

        grouped = Suggestion.list_grouped()
        if not grouped:
            self._render_empty_state(
                self.suggestions_list_frame, "\U0001F4A1", "No Suggestions Yet",
                "Be the first citizen to share an idea that can improve your community.",
                buttons=[("Create First Suggestion",
                          lambda: self.suggestion_title_entry.focus_set(), "solid")])
            return

        icon_map = {
            "Bus Stop": "\U0001F68F", "Library": "\U0001F4DA", "CCTV": "\U0001F4F9",
            "Park": "\U0001F333", "Public Toilet": "\U0001F6BB", "Speed Breaker": "\U0001F6A7",
            "Traffic Signal": "\U0001F6A6",
        }
        initials = "".join(w[0] for w in (self.user.full_name or "C").split()[:2]).upper() or "C"

        for s in grouped[:15]:
            card = dt.card(self.suggestions_list_frame, radius=dt.RADIUS_SM, fg_color=dt.CARD,
                            border_color=dt.BORDER)
            card.pack(fill="x", pady=6)
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT)
            dt.fade_in(card)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=18, pady=(16, 6))
            ctk.CTkLabel(top, text=icon_map.get(s["suggestion_type"], "\U0001F4A1"),
                         font=(dt.FONT_FAMILY, 20), text_color=dt.ACCENT, fg_color=dt.ACCENT_SOFT,
                         corner_radius=20, width=40, height=40).pack(side="left", padx=(0, 12))

            raw_desc = s["description"] or ""
            display_title = raw_desc.split("\n\n")[0][:70] if raw_desc else s["suggestion_type"]
            title_col = ctk.CTkFrame(top, fg_color="transparent")
            title_col.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(title_col, text=display_title, font=dt.FONT_BODY_BOLD, text_color=dt.TEXT,
                         anchor="w").pack(anchor="w")
            ctk.CTkLabel(title_col, text=s["suggestion_type"], font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         anchor="w").pack(anchor="w")

            status_text = s.get("status") or "Submitted"
            ctk.CTkLabel(top, text=f"  {status_text}  ", font=dt.FONT_SMALL_BOLD, text_color="white",
                         fg_color=dt.INFO if "Merged" in status_text else dt.SUCCESS,
                         corner_radius=dt.RADIUS_PILL).pack(side="right")

            body_text = raw_desc.split("\n\n", 1)[1] if "\n\n" in raw_desc else raw_desc
            if body_text:
                ctk.CTkLabel(card, text=body_text, font=dt.FONT_BODY, text_color=dt.TEXT_MUTED,
                             wraplength=820, justify="left", anchor="w").pack(anchor="w", padx=18, pady=(0, 8))

            meta = ctk.CTkFrame(card, fg_color="transparent")
            meta.pack(fill="x", padx=18, pady=(0, 16))
            ctk.CTkLabel(meta, text="", image=dt.initials_avatar(initials, size=26)).pack(side="left")
            ctk.CTkLabel(meta, text=f"  \U0001F4CD {s['location']}", font=dt.FONT_SMALL,
                         text_color=dt.TEXT_FAINT).pack(side="left")
            if s.get("created_at"):
                ctk.CTkLabel(meta, text=f"   \U0001F4C5 {s['created_at']}", font=dt.FONT_SMALL,
                             text_color=dt.TEXT_FAINT).pack(side="left")
            ctk.CTkLabel(meta, text=f"{s['supporter_count']} supporter(s)", font=dt.FONT_SMALL_BOLD,
                         text_color=dt.ACCENT).pack(side="right")

    # ------------------------------------------------------------------
    # TAB: GOVERNMENT SCHEMES
    # ------------------------------------------------------------------
    def _build_schemes_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)
        self._page_header(scroll, "\U0001F3DB\uFE0F", "Government Schemes",
                           "Explore welfare programs and benefits available to you.")

        rows = get_db().fetch_all("SELECT * FROM schemes ORDER BY category")
        if not rows:
            self._render_empty_state(scroll, "\U0001F3DB\uFE0F", "No Government Schemes Available",
                                      "Government schemes will appear here once published by the Admin.")
            return

        category_icons = {
            "Education": "\U0001F393", "Health": "\U0001FA7A", "Housing": "\U0001F3E0",
            "Agriculture": "\U0001F33E", "Employment": "\U0001F4BC", "Welfare": "\U0001F91D",
            "Women": "\U0001F469", "Pension": "\U0001F474", "Financial": "\U0001F4B0",
        }
        for r in rows:
            card = dt.card(scroll, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER)
            card.pack(fill="x", pady=8)
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT)
            dt.fade_in(card)

            ctk.CTkFrame(card, width=6, fg_color=dt.PRIMARY, corner_radius=0).pack(side="left", fill="y")

            body = ctk.CTkFrame(card, fg_color="transparent")
            body.pack(side="left", fill="both", expand=True, padx=18, pady=16)

            top = ctk.CTkFrame(body, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(top, text=category_icons.get(r["category"], "\U0001F3DB\uFE0F"),
                         font=(dt.FONT_FAMILY, 20), text_color=dt.ACCENT, fg_color=dt.ACCENT_SOFT,
                         corner_radius=20, width=40, height=40).pack(side="left", padx=(0, 12))
            title_col = ctk.CTkFrame(top, fg_color="transparent")
            title_col.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(title_col, text=r["name"], font=dt.FONT_H2, text_color=dt.TEXT,
                         anchor="w").pack(anchor="w")
            ctk.CTkLabel(title_col, text=f"  {r['category']}  ", font=dt.FONT_SMALL_BOLD,
                         fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                         corner_radius=dt.RADIUS_PILL).pack(anchor="w", pady=(4, 0))

            if r["eligibility"]:
                self._scheme_detail_row(body, "\u2713", "Eligibility", r["eligibility"])
            if r["benefits"]:
                self._scheme_detail_row(body, "\U0001F381", "Benefits", r["benefits"])
            if r["documents_required"]:
                self._scheme_detail_row(body, "\U0001F4C4", "Documents Required", r["documents_required"])

            btn_row = ctk.CTkFrame(body, fg_color="transparent")
            btn_row.pack(fill="x", pady=(14, 0))
            dt.solid_button(btn_row, "Apply", width=130, height=38,
                             command=lambda n=r["name"]: self._on_scheme_apply(n)).pack(side="left", padx=(0, 10))
            dt.ghost_button(btn_row, "Learn More", width=140, height=38,
                             command=lambda r=dict(r): self._on_scheme_learn_more(r)).pack(side="left")

    def _scheme_detail_row(self, parent, icon_text, label, value):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=(8, 0))
        ctk.CTkLabel(row, text=icon_text, font=dt.FONT_SMALL, text_color=dt.ACCENT,
                     width=18).pack(side="left", anchor="n")
        ctk.CTkLabel(row, text=f"{label}: ", font=dt.FONT_SMALL_BOLD, text_color=dt.TEXT_MUTED,
                     anchor="w").pack(side="left", anchor="n")
        ctk.CTkLabel(row, text=value, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, wraplength=740,
                     justify="left", anchor="w").pack(side="left", fill="x", expand=True)
        return row

    def _on_scheme_apply(self, scheme_name):
        styles.show_toast(self, f"Applications for \"{scheme_name}\" open soon. "
                                 f"Visit your nearest government office to apply.",
                           kind="info", title="Apply")

    def _on_scheme_learn_more(self, scheme):
        messagebox.showinfo(
            scheme["name"],
            f"Category: {scheme['category']}\n\n"
            f"Eligibility: {scheme['eligibility']}\n\n"
            f"Benefits: {scheme['benefits']}\n\n"
            f"Documents Required: {scheme['documents_required']}")

    # ------------------------------------------------------------------
    # TAB: DISASTER ALERTS (v2 - dedicated to Palani)
    # ------------------------------------------------------------------
    def _build_disaster_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)

        # ---- Header / Title Card ----------------------------------------
        dt.disaster_title_card(
            scroll,
            f"Disaster Alert Center - {config.PALANI_CITY_NAME}",
            f"{config.PALANI_CITY_NAME}, {config.PALANI_DISTRICT} District, {config.PALANI_STATE}",
        ).pack(fill="x", pady=(4, 16))

        # ---- Quick overview (status / active alerts / announcements) ----
        self.disaster_stats_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.disaster_stats_frame.pack(fill="x", pady=(0, 4))

        # --- Interactive Palani map -------------------------------------
        self._build_palani_map(scroll)

        # --- Live weather --------------------------------------------------
        weather_header = ctk.CTkFrame(scroll, fg_color="transparent")
        weather_header.pack(fill="x", pady=(26, 12))
        ctk.CTkLabel(weather_header, text="\U0001F326\uFE0F", font=(dt.FONT_FAMILY, 18),
                     fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                     width=38, height=38, corner_radius=dt.RADIUS_SM).pack(side="left", padx=(0, 12))
        dt.section_title(
            weather_header, "Live Weather", f"Real-time conditions for {config.PALANI_CITY_NAME}"
        ).pack(side="left")
        self.weather_banner_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.weather_banner_frame.pack(fill="x")
        self.weather_cards_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.weather_cards_frame.pack(fill="x", pady=(4, 0))

        # --- Disaster status -------------------------------------------
        dt.section_title(scroll, "Disaster Status").pack(anchor="w", pady=(22, 10))
        self.disaster_status_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.disaster_status_frame.pack(fill="x")

        # --- Announcements -----------------------------------------------
        dt.section_title(scroll, "Announcements").pack(anchor="w", pady=(22, 10))
        self.announcements_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.announcements_frame.pack(fill="both", expand=True)

        # --- Active alerts (admin-published, scoped to Palani/Dindigul) ---
        dt.section_title(scroll, "Active Alerts").pack(anchor="w", pady=(22, 10))
        self.alerts_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.alerts_frame.pack(fill="both", expand=True)

        self._render_weather()
        self._render_disaster_status()
        self._render_announcements()
        self._render_active_alerts()
        self._render_disaster_stats()

    # -- Map -------------------------------------------------------------
    def _build_palani_map(self, parent):
        # ---- Header / Title Card ---------------------------------------
        header = dt.card(parent, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        header.pack(fill="x", pady=(0, 12))
        header_row = ctk.CTkFrame(header, fg_color="transparent")
        header_row.pack(fill="x", padx=16, pady=12)
        icon_badge = ctk.CTkLabel(header_row, text="\U0001F5FA\uFE0F", font=(dt.FONT_FAMILY, 18),
                                   fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                                   width=38, height=38, corner_radius=dt.RADIUS_SM)
        icon_badge.pack(side="left", padx=(0, 12))
        dt.section_title(
            header_row, "Live Map", f"{config.PALANI_CITY_NAME}, {config.PALANI_DISTRICT} District"
        ).pack(side="left")
        live_pill = ctk.CTkLabel(header_row, text="  \u25CF  LIVE  ", font=dt.FONT_SMALL_BOLD,
                                  fg_color=dt.ACCENT_SOFT, text_color=dt.SUCCESS,
                                  corner_radius=dt.RADIUS_PILL)
        live_pill.pack(side="right", pady=2)

        # ---- Map Container Card -----------------------------------------
        map_card = dt.card(parent, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER_STRONG)
        map_card.pack(fill="x", pady=(0, 4))
        dt.fade_in(map_card)
        inner = ctk.CTkFrame(map_card, fg_color=dt.CARD)
        inner.pack(fill="both", expand=True, padx=14, pady=14)

        map_ok = False
        fallback_reason = ""
        if TkinterMapView is not None:
            # tkintermapview imported successfully - the package IS installed,
            # so build the real interactive widget. Any failure from here on
            # is a runtime/rendering issue, not a missing package, and must
            # never be reported to the user as "not installed".
            try:
                map_widget = TkinterMapView(inner, width=900, height=340, corner_radius=dt.RADIUS_SM)
                map_widget.pack(fill="both", expand=True)
                ctk.CTkLabel(inner, text="\u00a9 OpenStreetMap contributors", font=dt.FONT_SMALL,
                             text_color=dt.TEXT_MUTED).pack(anchor="e", padx=6)
                # Users can freely zoom/pan - the marker and starting center
                # are always Palani; nothing here ever re-centers the map
                # on a different city.
                map_widget.set_position(config.PALANI_LATITUDE, config.PALANI_LONGITUDE)
                map_widget.set_zoom(config.PALANI_MAP_DEFAULT_ZOOM)
                map_widget.set_marker(
                    config.PALANI_LATITUDE, config.PALANI_LONGITUDE,
                    text="\U0001F4CD CivicAI - Palani",
                )
                map_ok = True
            except Exception as e:
                print(f"[MAP WARNING] tkintermapview is installed but the map widget failed to load: {e}")
                fallback_reason = f"Map failed to load: {e}"
        else:
            # Only a genuine ImportError lands here - the package is not
            # importable in this Python environment.
            print(f"[MAP WARNING] tkintermapview is not installed: {TKINTERMAPVIEW_IMPORT_ERROR}")
            fallback_reason = "Run: pip install tkintermapview\nfor the interactive zoom/pan map."

        # Fallback - only reached if tkintermapview truly isn't importable,
        # or the widget raised an error while rendering (e.g. no network
        # access to map tiles). Still clearly dedicated to Palani, never
        # another city, and never claims "not installed" when it is.
        if not map_ok:
            placeholder = dt.card(inner, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            placeholder.pack(fill="both", expand=True)
            ctk.CTkLabel(placeholder, text="\U0001F5FA\uFE0F", font=(dt.FONT_FAMILY, 30),
                         text_color=dt.ACCENT).pack(pady=(40, 6))
            ctk.CTkLabel(
                placeholder,
                text=f"{config.PALANI_CITY_NAME} Map\n"
                     f"({config.PALANI_LATITUDE}, {config.PALANI_LONGITUDE})\n\n"
                     f"{fallback_reason}",
                font=dt.FONT_BODY, text_color=dt.TEXT_MUTED, justify="center",
            ).pack(expand=True, pady=(0, 40))

        # Always-available fallback: opens Google Maps in the browser (no API key).
        # Map tiles load in background threads, so a tile-server error such as
        # HTTP 403 never raises here and the try/except above cannot catch it.
        gmaps_row = ctk.CTkFrame(map_card, fg_color="transparent")
        gmaps_row.pack(fill="x", padx=14, pady=(0, 14))
        dt.ghost_button(
            gmaps_row, "Open in Google Maps", icon_text="\U0001F5FA", width=200, height=36,
            command=lambda: self._open_map(
                config.PALANI_CITY_NAME, f"{config.PALANI_DISTRICT}, {config.PALANI_STATE}"),
        ).pack(side="left")

    # -- Live weather ------------------------------------------------------
    def _render_weather(self):
        for w in self.weather_banner_frame.winfo_children():
            w.destroy()
        cached = self._get_cached_weather()
        self._render_weather_cards(cached)

        if self.location_permission_granted:
            self._start_weather_fetch(show_loading_banner=True)
        else:
            self._render_weather_offline_banner()

    def _start_weather_fetch(self, show_loading_banner=False):
        for w in self.weather_banner_frame.winfo_children():
            w.destroy()
        if show_loading_banner:
            ctk.CTkLabel(self.weather_banner_frame, text="🔄 Fetching latest live weather for Palani...",
                         font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(anchor="w", pady=(0, 6))
        threading.Thread(target=self._fetch_weather_worker, daemon=True).start()

    def _fetch_weather_worker(self):
        # Any network/parsing failure becomes data=None, which
        # _on_weather_fetched already shows as a warning banner with the
        # last cached weather - never fake data, and never left "Fetching...".
        try:
            data = fetch_live_palani_weather()
        except Exception as e:
            print(f"[WEATHER ERROR] Live weather fetch failed: {e}")
            data = None
        # Hop back onto the Tk main thread before touching any widget.
        try:
            self.after(0, lambda: self._on_weather_fetched(data))
        except Exception:
            pass  # window was closed while the request was running

    def _on_weather_fetched(self, data):
        if not self.winfo_exists():
            return
        for w in self.weather_banner_frame.winfo_children():
            w.destroy()

        if data:
            self._save_weather_cache(data)
            ctk.CTkLabel(
                self.weather_banner_frame,
                text=f"✅ Live weather updated just now for {config.PALANI_CITY_NAME}.",
                font=dt.FONT_SMALL_BOLD, text_color=dt.SUCCESS,
            ).pack(anchor="w", pady=(0, 6))
            self._render_weather_cards(data)
        elif self.location_permission_granted:
            ctk.CTkLabel(
                self.weather_banner_frame,
                text="⚠️ Could not fetch live weather right now (check your connection). "
                     "Showing the last available weather data.",
                font=dt.FONT_SMALL, text_color=dt.WARNING, wraplength=850, justify="left",
            ).pack(anchor="w", pady=(0, 6))
        else:
            self._render_weather_offline_banner()

    def _render_weather_offline_banner(self):
        banner = dt.card(self.weather_banner_frame, radius=dt.RADIUS_SM,
                          border_color=dt.WARNING, fg_color=dt.CARD_ALT)
        banner.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(
            banner,
            text="Showing the last available weather data.\n"
                 "Enable Location and Refresh to get the latest live weather.",
            font=dt.FONT_BODY, text_color=dt.TEXT, justify="left",
        ).pack(anchor="w", padx=16, pady=(14, 8))
        btn_row = ctk.CTkFrame(banner, fg_color="transparent")
        btn_row.pack(anchor="w", padx=16, pady=(0, 14))
        dt.ghost_button(btn_row, "Enable Location", icon_text="📍",
                         command=self._on_enable_location, width=190, height=38).pack(side="left", padx=(0, 8))
        dt.solid_button(btn_row, "Refresh Weather", icon_text="🔄",
                         command=self._on_refresh_weather, width=190, height=38).pack(side="left")

    def _on_enable_location(self):
        granted = request_location_permission(self)
        self.location_permission_granted = granted
        if granted:
            self._start_weather_fetch(show_loading_banner=True)
        else:
            for w in self.weather_banner_frame.winfo_children():
                w.destroy()
            self._render_weather_offline_banner()

    def _on_refresh_weather(self):
        # Refresh always attempts a fresh live fetch immediately - no
        # restart needed, regardless of when Location was enabled.
        self._start_weather_fetch(show_loading_banner=True)

    def _render_weather_cards(self, data):
        for w in self.weather_cards_frame.winfo_children():
            w.destroy()

        if not data:
            empty = dt.card(self.weather_cards_frame, fg_color=dt.CARD, border_color=dt.BORDER)
            empty.pack(fill="x", pady=6)
            ctk.CTkLabel(empty, text="No weather data available yet. Enable Location or press Refresh Weather.",
                         font=dt.FONT_BODY, text_color=dt.TEXT_MUTED).pack(padx=16, pady=16)
            return

        # ---- Hero: current temperature & condition -----------------------
        hero = dt.card(self.weather_cards_frame, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER_STRONG)
        hero.pack(fill="x", pady=(0, 14))
        dt.fade_in(hero)
        hero_row = ctk.CTkFrame(hero, fg_color="transparent")
        hero_row.pack(fill="x", padx=22, pady=20)
        ctk.CTkLabel(hero_row, text="\U0001F324", font=(dt.FONT_FAMILY, 32), text_color=dt.ACCENT,
                     fg_color=dt.ACCENT_SOFT, corner_radius=34, width=68, height=68).pack(side="left", padx=(0, 18))
        hero_text = ctk.CTkFrame(hero_row, fg_color="transparent")
        hero_text.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(hero_text, text=config.PALANI_CITY_NAME, font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w")
        ctk.CTkLabel(hero_text, text=self._fmt(data.get("temperature_c"), "°C"),
                     font=(dt.FONT_FAMILY, 40, "bold"), text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(hero_text, text=f"{data.get('condition') or '—'}  ·  "
                                      f"Feels like {self._fmt(data.get('feels_like_c'), '°C')}",
                     font=dt.FONT_BODY, text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(2, 0))
        ctk.CTkLabel(hero_text, text=f"Last updated: {self._format_timestamp(data.get('updated_at'))}",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_FAINT, anchor="w").pack(anchor="w", pady=(6, 0))

        # ---- Weather Details: humidity / wind / rain / UV / pressure / -----
        # ---- visibility / feels-like grid, each a modern icon-badge card ---
        ctk.CTkLabel(self.weather_cards_frame, text="Weather Details", font=dt.FONT_SMALL_BOLD,
                     text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(0, 8))

        metrics = [
            ("🌡", "Feels Like", self._fmt(data.get("feels_like_c"), "°C")),
            ("💧", "Humidity", self._fmt(data.get("humidity_pct"), "%")),
            ("🌬", "Wind Speed", self._fmt(data.get("wind_speed_kmh"), " km/h")),
            ("🌧", "Rain Chance", self._fmt(data.get("rain_chance_pct"), "%")),
            ("🌤", "UV Index", self._fmt(data.get("uv_index"), "")),
            ("📈", "Pressure", self._fmt(data.get("pressure_hpa"), " hPa")),
            ("👁", "Visibility", self._fmt(data.get("visibility_km"), " km")),
        ]

        grid = ctk.CTkFrame(self.weather_cards_frame, fg_color="transparent")
        grid.pack(fill="x")
        cols = 4
        for i, (icon_text, label, value) in enumerate(metrics):
            card = dt.card(grid, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            card.grid(row=i // cols, column=i % cols, padx=6, pady=6, sticky="nsew")
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT)
            ctk.CTkLabel(card, text=icon_text, font=(dt.FONT_FAMILY, 18), text_color=dt.ACCENT,
                         fg_color=dt.ACCENT_SOFT, corner_radius=18, width=36, height=36).pack(pady=(14, 8))
            ctk.CTkLabel(card, text=str(value), font=dt.FONT_BODY_BOLD,
                         text_color=dt.TEXT).pack()
            ctk.CTkLabel(card, text=label, font=dt.FONT_SMALL,
                         text_color=dt.TEXT_MUTED).pack(pady=(2, 14))
        for c in range(cols):
            grid.grid_columnconfigure(c, weight=1)

    @staticmethod
    def _fmt(value, suffix=""):
        if value is None:
            return "—"
        try:
            return f"{round(float(value), 1)}{suffix}"
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _format_timestamp(iso_str):
        if not iso_str:
            return "—"
        try:
            return datetime.fromisoformat(iso_str).strftime("%d %b, %I:%M %p")
        except ValueError:
            return iso_str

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

    # -- Disaster alert targeting + live refresh --------------------------
    @staticmethod
    def _norm_place(value):
        """Lower-case, trim and drop a trailing 'District'/'Taluk' word so that
        'Dindigul', 'dindigul ' and 'Dindigul District' all compare equal."""
        text = re.sub(r"\s+", " ", (value or "").strip().lower())
        return re.sub(r"\s+(district|taluk|taluka)$", "", text).strip()

    def _get_applicable_alerts(self):
        """Admin-published alerts that target this citizen's Disaster Alert page.

        Rules (same as the Admin form / db_manager comment):
          * blank district  -> applies to every area
          * district set    -> must match the Palani page's district / city
                               (or the citizen's own registered district)
          * taluk blank     -> applies to the whole district
          * taluk set       -> must match the Palani page's city or the
                               citizen's own registered taluk
        """
        rows = get_db().fetch_all("SELECT * FROM disaster_alerts ORDER BY created_at DESC")
        districts = {self._norm_place(getattr(config, "PALANI_DISTRICT", "")),
                     self._norm_place(getattr(config, "PALANI_CITY_NAME", "")),
                     self._norm_place(getattr(self.user, "district", ""))}
        taluks = {self._norm_place(getattr(config, "PALANI_CITY_NAME", "")),
                  self._norm_place(getattr(self.user, "taluk", ""))}
        districts.discard("")
        taluks.discard("")

        matched = []
        for r in rows:
            alert_district = self._norm_place(r["district"])
            alert_taluk = self._norm_place(r["taluk"])
            if alert_district and alert_district not in districts:
                continue
            if alert_taluk and alert_taluk not in taluks:
                continue
            matched.append(r)
        return matched

    def _refresh_disaster_views(self):
        """Re-read status / announcements / alerts from the database."""
        try:
            self._render_disaster_status()
            self._render_announcements()
            self._render_active_alerts()
            self._render_disaster_stats()
        except Exception as e:  # never let a refresh crash the dashboard
            print(f"[CITIZEN DISASTER REFRESH WARNING] {e}")

    def _on_tab_changed(self):
        if self.tabview.get() == "Disaster Alerts":
            self._refresh_disaster_views()

    def _schedule_disaster_refresh(self):
        """Poll every 10 s while the Disaster Alerts tab is open so alerts that
        Admin publishes appear without re-login."""
        try:
            if not self.winfo_exists():
                return
            if self.tabview.get() == "Disaster Alerts":
                self._refresh_disaster_views()
            self._disaster_refresh_job = self.after(10000, self._schedule_disaster_refresh)
        except Exception:
            pass

    # -- Quick overview stats (status / active alerts / announcements) ----
    def _render_disaster_stats(self):
        for w in self.disaster_stats_frame.winfo_children():
            w.destroy()
        row = get_db().fetch_one("SELECT * FROM disaster_status WHERE id = 1")
        status = (row["status"] if row else "NORMAL") or "NORMAL"
        info = config.DISASTER_STATUS_LEVELS.get(status, config.DISASTER_STATUS_LEVELS["NORMAL"])
        alerts_count = len(self._get_applicable_alerts())
        announcements_count = len(get_db().fetch_all("SELECT * FROM announcements"))

        grid = ctk.CTkFrame(self.disaster_stats_frame, fg_color="transparent")
        grid.pack(fill="x")
        cols = 3
        for i in range(cols):
            grid.grid_columnconfigure(i, weight=1)
        stats = [
            ("\U0001F6E1\uFE0F", "Status", info["label"], info["color"]),
            ("\U0001F6A8", "Active Alerts", alerts_count, dt.DANGER if alerts_count else dt.SUCCESS),
            ("\U0001F4E2", "Announcements", announcements_count, dt.ACCENT),
        ]
        for i, (icon_text, label, value, color) in enumerate(stats):
            cell = dt.stat_mini_card(grid, icon_text, label, value, color=color)
            cell.grid(row=0, column=i, sticky="nsew", padx=5, pady=5)

    # -- Disaster status (admin-controlled) -------------------------------
    def _render_disaster_status(self):
        for w in self.disaster_status_frame.winfo_children():
            w.destroy()
        row = get_db().fetch_one("SELECT * FROM disaster_status WHERE id = 1")
        status = (row["status"] if row else "NORMAL") or "NORMAL"
        info = config.DISASTER_STATUS_LEVELS.get(status, config.DISASTER_STATUS_LEVELS["NORMAL"])

        if status == "NORMAL":
            subtitle = f"No Disaster Alerts for {config.PALANI_CITY_NAME}."
        else:
            subtitle = f"Please stay alert and follow official instructions for {config.PALANI_CITY_NAME}."
        badge = dt.disaster_status_badge(
            self.disaster_status_frame, f"Current Status: {info['label']}", info["color"], subtitle)
        badge.pack(fill="x", pady=6)

    # -- Announcements (admin-controlled) ----------------------------------
    def _render_announcements(self):
        for w in self.announcements_frame.winfo_children():
            w.destroy()
        rows = get_db().fetch_all("SELECT * FROM announcements ORDER BY pinned DESC, created_at DESC")
        if not rows:
            card = dt.card(self.announcements_frame, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            card.pack(fill="x", pady=6)
            ctk.CTkLabel(card, text="No announcements yet.", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).pack(padx=16, pady=16)
            return

        for r in rows:
            color = dt.ACCENT if r["pinned"] else dt.BORDER_STRONG
            icon = "\U0001F4CC" if r["pinned"] else "\U0001F4E2"
            title_text = r["title"] or "Announcement"
            card = dt.alert_info_card(self.announcements_frame, icon, title_text, r["message"], color=color)
            card.pack(fill="x", pady=4)

    # -- Active alerts (existing admin-published alerts, scoped to Palani) --
    def _render_active_alerts(self):
        for w in self.alerts_frame.winfo_children():
            w.destroy()
        rows = self._get_applicable_alerts()

        if not rows:
            safe_card = dt.disaster_status_badge(
                self.alerts_frame, "No Disaster Alerts Available",
                dt.SUCCESS, f"{config.PALANI_CITY_NAME} is currently safe.")
            safe_card.pack(fill="x", pady=6)
            return

        for r in rows:
            title_text = f"{r['alert_type']}  \u00b7  {r['severity']} severity"
            meta = f"Area: {r['area']}"
            card = dt.alert_info_card(self.alerts_frame, "\U0001F6A8", title_text, r["message"],
                                       meta=meta, color=dt.DANGER)
            card.pack(fill="x", pady=6)

    # ------------------------------------------------------------------
    # TAB: GOVERNMENT EVENTS
    # ------------------------------------------------------------------
    def _build_events_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)
        self._page_header(scroll, "\U0001F4C5", "Government Events",
                           "Upcoming public programs, camps and community events.")

        rows = get_db().fetch_all("SELECT * FROM government_events ORDER BY event_date")
        if not rows:
            self._render_empty_state(scroll, "\U0001F4C5", "No Government Events Available",
                                      "Check back soon for upcoming government events in your area.")
            return

        for r in rows:
            card = dt.card(scroll, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER)
            card.pack(fill="x", pady=8)
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT)
            dt.fade_in(card)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=18, pady=(16, 6))
            ctk.CTkLabel(top, text="\U0001F4C6", font=(dt.FONT_FAMILY, 20), text_color=dt.ACCENT,
                         fg_color=dt.ACCENT_SOFT, corner_radius=20, width=40, height=40).pack(
                side="left", padx=(0, 12))
            title_col = ctk.CTkFrame(top, fg_color="transparent")
            title_col.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(title_col, text=r["title"], font=dt.FONT_H2, text_color=dt.TEXT,
                         anchor="w").pack(anchor="w")
            ctk.CTkLabel(title_col, text=f"  {r['event_type']}  ", font=dt.FONT_SMALL_BOLD,
                         fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                         corner_radius=dt.RADIUS_PILL).pack(anchor="w", pady=(4, 0))

            meta = ctk.CTkFrame(card, fg_color="transparent")
            meta.pack(fill="x", padx=18, pady=(0, 6))
            if r["event_date"]:
                ctk.CTkLabel(meta, text=f"\U0001F5D3\uFE0F {r['event_date']}", font=dt.FONT_SMALL,
                             text_color=dt.TEXT_MUTED).pack(side="left", padx=(0, 18))
            if r["location"]:
                ctk.CTkLabel(meta, text=f"\U0001F4CD {r['location']}", font=dt.FONT_SMALL,
                             text_color=dt.TEXT_MUTED).pack(side="left")

            if r["description"]:
                ctk.CTkLabel(card, text=r["description"], font=dt.FONT_BODY, text_color=dt.TEXT_MUTED,
                             wraplength=820, justify="left", anchor="w").pack(
                    anchor="w", padx=18, pady=(2, 14))
            else:
                ctk.CTkFrame(card, height=8, fg_color="transparent").pack()

            btn_row = ctk.CTkFrame(card, fg_color="transparent")
            btn_row.pack(fill="x", padx=18, pady=(0, 16))
            dt.solid_button(btn_row, "Register", icon_text="\U0001F4C5", width=150, height=36,
                             command=lambda t=r["title"]: self._on_event_register(t)).pack(side="left")

    def _on_event_register(self, event_title):
        styles.show_toast(self, f"You're on the list for \"{event_title}\". "
                                 f"We'll notify you with updates.", kind="success", title="Registered")

    # ------------------------------------------------------------------
    # TAB: EMERGENCY NUMBERS
    # ------------------------------------------------------------------
    def _build_emergency_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)
        self._page_header(scroll, "\U0001F6A8", "Emergency Numbers",
                           "Tap to call or copy - help is one tap away.", icon_color=dt.DANGER)

        dept_icons = {
            "Police": "\U0001F46E", "Fire": "\U0001F692", "Ambulance": "\U0001F691",
            "Women Helpline": "\U0001F6E1\uFE0F", "Child Helpline": "\U0001F9D2",
        }

        grid = ctk.CTkFrame(scroll, fg_color="transparent")
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)

        for i, (name, number) in enumerate(config.EMERGENCY_NUMBERS.items()):
            card = dt.card(grid, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.DANGER, border_width=2)
            card.grid(row=i // 2, column=i % 2, sticky="nsew",
                      padx=(0, 8) if i % 2 == 0 else (8, 0), pady=8)
            dt.bind_hover(card, base_border=dt.DANGER, hover_border=dt.ACCENT)
            dt.fade_in(card)

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="both", expand=True, padx=20, pady=18)

            top = ctk.CTkFrame(inner, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(top, text=dept_icons.get(name, "\U0001F6A8"), font=(dt.FONT_FAMILY, 22),
                         text_color=dt.DANGER, fg_color="#3A1620", corner_radius=24,
                         width=48, height=48).pack(side="left", padx=(0, 14))
            text_col = ctk.CTkFrame(top, fg_color="transparent")
            text_col.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(text_col, text=name, font=dt.FONT_H2, text_color=dt.TEXT, anchor="w").pack(anchor="w")
            ctk.CTkLabel(text_col, text=number, font=(dt.FONT_FAMILY, 24, "bold"),
                         text_color=dt.DANGER, anchor="w").pack(anchor="w", pady=(2, 0))

            btn_row = ctk.CTkFrame(inner, fg_color="transparent")
            btn_row.pack(fill="x", pady=(16, 0))
            ctk.CTkButton(btn_row, text=f"\U0001F4DE  Call", command=lambda n=number: self._call_number(n),
                          fg_color=dt.DANGER, hover_color="#C0392B", corner_radius=20, height=42,
                          font=dt.FONT_BUTTON).pack(side="left", fill="x", expand=True, padx=(0, 8))
            dt.ghost_button(btn_row, "Copy", icon_text="\U0001F4CB", width=100, height=42,
                             command=lambda n=number: self._copy_number(n)).pack(side="left")

    # ------------------------------------------------------------------
    # TAB: NEARBY OFFICES
    # ------------------------------------------------------------------
    def _build_offices_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)

        top = ctk.CTkFrame(scroll, fg_color="transparent")
        top.pack(fill="x", pady=(4, 4))
        header_wrap = ctk.CTkFrame(top, fg_color="transparent")
        header_wrap.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(header_wrap, text="\U0001F3E2", font=dt.FONT_ICON_XL, text_color=dt.ACCENT,
                     fg_color=dt.ACCENT_SOFT, corner_radius=dt.RADIUS_SM,
                     width=56, height=56).pack(side="left", padx=(0, 14))
        subtitle = f"Offices registered for {self.user.district or 'your area'}"
        if self.user.taluk:
            subtitle += f", {self.user.taluk}"
        dt.section_title(header_wrap, "Nearby Government Offices", subtitle).pack(side="left")
        dt.ghost_button(top, "Refresh", icon_text="\u21BB", width=120, height=40,
                         command=self._refresh_offices).pack(side="right")

        self.offices_list_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.offices_list_frame.pack(fill="both", expand=True, pady=(18, 0))
        self._refresh_offices()

    def _refresh_offices(self):
        for w in self.offices_list_frame.winfo_children():
            w.destroy()

        offices = GovernmentOffice.list_for_location(self.user.district, self.user.taluk)
        if not offices:
            self._render_empty_state(
                self.offices_list_frame, "\U0001F3E2", "No Government Offices Found",
                "No nearby government offices are currently available for your registered area.",
                buttons=[("Refresh", self._refresh_offices, "solid"),
                         ("Search Again", self._refresh_offices, "ghost")])
            return

        for office in offices:
            self._render_location_card(self.offices_list_frame, icon_text="\U0001F3E2",
                                        name=office["name"], type_label=office["office_type"],
                                        address=office["address"], phone=office["phone"])

    # ------------------------------------------------------------------
    # TAB: NEARBY HOSPITALS
    # ------------------------------------------------------------------
    def _build_hospitals_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)

        top = ctk.CTkFrame(scroll, fg_color="transparent")
        top.pack(fill="x", pady=(4, 4))
        header_wrap = ctk.CTkFrame(top, fg_color="transparent")
        header_wrap.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(header_wrap, text="\U0001F3E5", font=dt.FONT_ICON_XL, text_color=dt.DANGER,
                     fg_color=dt.ACCENT_SOFT, corner_radius=dt.RADIUS_SM,
                     width=56, height=56).pack(side="left", padx=(0, 14))
        subtitle = f"Hospitals registered for {self.user.district or 'your area'}"
        if self.user.taluk:
            subtitle += f", {self.user.taluk}"
        dt.section_title(header_wrap, "Nearby Government Hospitals", subtitle).pack(side="left")
        dt.ghost_button(top, "Refresh", icon_text="\u21BB", width=120, height=40,
                         command=self._refresh_hospitals).pack(side="right")

        self.hospitals_list_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.hospitals_list_frame.pack(fill="both", expand=True, pady=(18, 0))
        self._refresh_hospitals()

    def _refresh_hospitals(self):
        for w in self.hospitals_list_frame.winfo_children():
            w.destroy()

        hospitals = GovernmentHospital.list_for_location(self.user.district, self.user.taluk)
        if not hospitals:
            self._render_empty_state(
                self.hospitals_list_frame, "\U0001F3E5", "No Government Hospitals Found",
                "No nearby government hospitals are currently available for your registered area.",
                buttons=[("Refresh", self._refresh_hospitals, "solid"),
                         ("Search Again", self._refresh_hospitals, "ghost")])
            return

        for hosp in hospitals:
            self._render_location_card(self.hospitals_list_frame, icon_text="\U0001F3E5",
                                        name=hosp["name"], type_label=hosp["hospital_type"],
                                        address=hosp["address"], phone=hosp["phone"], emergency=True)

    def _render_location_card(self, parent, icon_text, name, type_label, address, phone, emergency=False):
        """Shared premium card for both Nearby Offices and Nearby Hospitals."""
        card = dt.card(parent, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.BORDER)
        card.pack(fill="x", pady=7)
        dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT)
        dt.fade_in(card)

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=16)

        icon_color = dt.DANGER if emergency else dt.ACCENT
        ctk.CTkLabel(row, text=icon_text, font=(dt.FONT_FAMILY, 22), text_color=icon_color,
                     fg_color=dt.ACCENT_SOFT, corner_radius=24, width=48, height=48).pack(
            side="left", padx=(0, 14), anchor="n")

        info = ctk.CTkFrame(row, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True)
        top_line = ctk.CTkFrame(info, fg_color="transparent")
        top_line.pack(fill="x")
        ctk.CTkLabel(top_line, text=name, font=dt.FONT_BODY_BOLD, text_color=dt.TEXT,
                     anchor="w").pack(side="left")
        if type_label:
            ctk.CTkLabel(top_line, text=f"  {type_label}  ", font=dt.FONT_SMALL_BOLD,
                         fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                         corner_radius=dt.RADIUS_PILL).pack(side="left", padx=(10, 0))
        if emergency:
            ctk.CTkLabel(top_line, text="  24x7 Emergency  ", font=dt.FONT_SMALL_BOLD,
                         fg_color="#3A1620", text_color=dt.DANGER,
                         corner_radius=dt.RADIUS_PILL).pack(side="left", padx=(8, 0))
        if address:
            ctk.CTkLabel(info, text=f"\U0001F4CD {address}", font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         wraplength=640, justify="left", anchor="w").pack(anchor="w", pady=(6, 0))
        if phone:
            ctk.CTkLabel(info, text=f"\U0001F4DE {phone}", font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         anchor="w").pack(anchor="w", pady=(2, 0))

        btn_col = ctk.CTkFrame(row, fg_color="transparent")
        btn_col.pack(side="right")
        if phone:
            dt.solid_button(btn_col, "Call", icon_text="\U0001F4DE", width=150, height=34,
                             command=lambda p=phone: self._call_number(p)).pack(pady=(0, 6))
        dt.ghost_button(btn_col, "View on Map", icon_text="\U0001F5FA", width=150, height=34,
                         command=lambda n=name, a=address: self._open_map(n, a)).pack(pady=(0, 6))
        dt.ghost_button(btn_col, "Directions", icon_text="\U0001F9ED", width=150, height=34,
                         command=lambda n=name, a=address: self._open_directions(n, a)).pack()
        return card

    # ------------------------------------------------------------------
    # TAB: AI CHATBOT
    # ------------------------------------------------------------------
    def _build_chatbot_tab(self, tab):
        container = ctk.CTkFrame(tab, fg_color="transparent")
        container.pack(fill="both", expand=True)

        # ---- Header / Title Card ---------------------------------------
        header = dt.card(container, fg_color=dt.CARD, border_color=dt.BORDER)
        header.pack(fill="x", pady=(4, 14))
        header_row = ctk.CTkFrame(header, fg_color="transparent")
        header_row.pack(fill="x", padx=20, pady=16)
        ctk.CTkLabel(header_row, text="\U0001F916", font=dt.FONT_ICON_XL, text_color=dt.ACCENT,
                     fg_color=dt.PRIMARY_SOFT, corner_radius=26, width=52, height=52).pack(side="left", padx=(0, 14))
        title_col = ctk.CTkFrame(header_row, fg_color="transparent")
        title_col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(title_col, text="CivicAI Assistant", font=dt.FONT_H1,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(title_col, text="\U0001F7E2 Online  •  Ask about complaints, schemes, alerts, offices & hospitals",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w", pady=(2, 0))

        # ---- Chat / Scroll Area -----------------------------------------
        chat_card = dt.card(container, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
        chat_card.pack(fill="both", expand=True, pady=(0, 12))

        self.chat_history = ctk.CTkTextbox(
            chat_card, height=380, state="disabled", wrap="word",
            fg_color="transparent", text_color=dt.TEXT, font=dt.FONT_BODY,
            border_width=0, corner_radius=dt.RADIUS, activate_scrollbars=True,
        )
        self.chat_history.pack(fill="both", expand=True, padx=14, pady=14)
        self.chat_history.tag_config("user_name", foreground=dt.ACCENT)
        self.chat_history.tag_config("bot_name", foreground=dt.PRIMARY)
        self.chat_history.tag_config("msg_body", foreground=dt.TEXT)

        # ---- Input Box + Send Button -------------------------------------
        input_row = ctk.CTkFrame(container, fg_color="transparent")
        input_row.pack(fill="x")
        self.chat_entry = ctk.CTkEntry(
            input_row, placeholder_text="Ask about my complaint, schemes, alerts, offices, hospitals...",
            height=44, corner_radius=dt.RADIUS_SM, fg_color=dt.CARD, border_width=1,
            border_color=dt.BORDER, text_color=dt.TEXT, font=dt.FONT_BODY,
            placeholder_text_color=dt.TEXT_FAINT,
        )
        self.chat_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.chat_entry.bind("<Return>", lambda e: self._send_chat_message())
        ctk.CTkButton(
            input_row, text="\u27A4  Send", width=110, height=44, command=self._send_chat_message,
            corner_radius=dt.RADIUS_SM, font=dt.FONT_BUTTON, fg_color=dt.PRIMARY,
            hover_color=dt.PRIMARY_DARK, text_color="white",
        ).pack(side="left")

        self._append_chat("CivicAI Assistant",
                           "Hello! I'm your CivicAI Government Assistant. Ask me about your complaint "
                           "status, government schemes, disaster alerts, nearby offices/hospitals, "
                           "emergency numbers, or how to file a complaint.")

    def _append_chat(self, sender, message):
        is_user = sender == "You"
        icon = "\U0001F9D1" if is_user else "\U0001F916"
        name_tag = "user_name" if is_user else "bot_name"
        self.chat_history.configure(state="normal")
        self.chat_history.insert("end", f"{icon}  {sender}\n", name_tag)
        self.chat_history.insert("end", f"{message}\n\n", "msg_body")
        self.chat_history.configure(state="disabled")
        self.chat_history.see("end")

    def _send_chat_message(self):
        message = self.chat_entry.get().strip()
        if not message:
            return
        self._append_chat("You", message)
        self.chat_entry.delete(0, "end")
        reply = get_bot_response(message, user_id=self.user.user_id)
        self._append_chat("CivicAI Assistant", reply)

    # ------------------------------------------------------------------
    # TAB: DASHBOARD (premium Citizen Dashboard home page)
    # ------------------------------------------------------------------
    # Everything below is new, additive UI for the redesigned landing
    # tab. It only ever *reads* existing data through the existing
    # models / db_manager / weather_service functions above (Complaint,
    # get_db(), self._get_cached_weather(), self._build_palani_map(),
    # self._send_chat_message()) and never touches backend, database
    # schema, auth, or any other screen's logic.
    def _build_dashboard_home_tab(self, tab):
        outer = ctk.CTkScrollableFrame(tab, fg_color=dt.BG)
        outer.pack(fill="both", expand=True)
        outer.grid_columnconfigure(0, weight=1)

        row = 0
        self._build_welcome_card(outer).grid(row=row, column=0, sticky="nsew", pady=(4, 18)); row += 1
        self._build_quick_stats(outer).grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1
        self._build_quick_actions(outer).grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1
        self._build_recent_complaints_card(outer).grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1

        split = ctk.CTkFrame(outer, fg_color="transparent")
        split.grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1
        split.grid_columnconfigure(0, weight=1)
        split.grid_columnconfigure(1, weight=1)
        self._build_weather_preview_card(split).grid(row=0, column=0, sticky="nsew", padx=(0, 11))
        self._build_map_preview_card(split).grid(row=0, column=1, sticky="nsew", padx=(11, 0))

        self._build_ai_assistant_card(outer).grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1
        self._build_schemes_preview_card(outer).grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1
        self._build_analytics_card(outer).grid(row=row, column=0, sticky="nsew", pady=(0, 22)); row += 1
        self._build_dashboard_footer(outer).grid(row=row, column=0, sticky="nsew", pady=(0, 4)); row += 1

    # -- data helper --------------------------------------------------
    def _dashboard_stats(self):
        complaints = Complaint.list_for_user(self.user.user_id)
        total = len(complaints)
        pending = sum(1 for c in complaints if c.get("status") in ("Received", "Verified"))
        in_progress = sum(1 for c in complaints if c.get("status") in ("Assigned", "In Progress"))
        resolved = sum(1 for c in complaints if c.get("status") == "Completed")
        return {
            "complaints": complaints, "total": total, "pending": pending,
            "in_progress": in_progress, "resolved": resolved,
        }

    # -- Welcome card ---------------------------------------------------
    def _build_welcome_card(self, parent):
        hour = datetime.now().hour
        greeting = "Good Morning" if hour < 12 else ("Good Afternoon" if hour < 17 else "Good Evening")

        outer = dt.card(parent, radius=dt.RADIUS, fg_color=dt.CARD, border_color=dt.ACCENT, border_width=2)
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_columnconfigure(1, weight=0)
        dt.fade_in(outer)

        left = ctk.CTkFrame(outer, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=28, pady=26)
        ctk.CTkLabel(left, text=greeting + ",", font=dt.FONT_H2, text_color=dt.TEXT_MUTED,
                     anchor="w").pack(anchor="w")
        ctk.CTkLabel(left, text=self.user.full_name, font=dt.FONT_DISPLAY, text_color=dt.ACCENT,
                     anchor="w").pack(anchor="w", pady=(2, 6))
        ctk.CTkLabel(left, text="\u2728 Building a Better Palani Together", font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")

        right = ctk.CTkFrame(outer, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e", padx=28, pady=26)
        self._welcome_date_lbl = ctk.CTkLabel(right, text="", font=dt.FONT_BODY_BOLD,
                                               text_color=dt.TEXT, anchor="e")
        self._welcome_date_lbl.pack(anchor="e")
        self._welcome_time_lbl = ctk.CTkLabel(right, text="", font=dt.FONT_H1,
                                               text_color=dt.ACCENT, anchor="e")
        self._welcome_time_lbl.pack(anchor="e", pady=(2, 6))

        cached = self._get_cached_weather()
        weather_text = "Weather unavailable"
        if cached:
            temp = self._fmt(cached.get("temperature_c"), "\u00b0C")
            cond = cached.get("condition") or "\u2014"
            weather_text = f"\U0001F324  {temp}  \u00b7  {cond}"
        ctk.CTkLabel(right, text=weather_text, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                     anchor="e").pack(anchor="e")

        self._tick_welcome_clock()
        return outer

    def _tick_welcome_clock(self):
        if not hasattr(self, "_welcome_time_lbl") or not self._welcome_time_lbl.winfo_exists():
            return
        now = datetime.now()
        self._welcome_date_lbl.configure(text=now.strftime("%A, %d %B %Y"))
        self._welcome_time_lbl.configure(text=now.strftime("%I:%M:%S %p"))
        self.after(1000, self._tick_welcome_clock)

    # -- Quick stats ------------------------------------------------------
    def _build_quick_stats(self, parent):
        stats = self._dashboard_stats()
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        for c in range(4):
            wrap.grid_columnconfigure(c, weight=1)

        cards = [
            ("\U0001F4CB", "Total Complaints", stats["total"], dt.ACCENT),
            ("\u23F3", "Pending", stats["pending"], dt.WARNING),
            ("\U0001F504", "In Progress", stats["in_progress"], "#FB923C"),
            ("\u2705", "Resolved", stats["resolved"], dt.SUCCESS),
        ]
        for i, (icon_text, label, value, color) in enumerate(cards):
            c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            dt.bind_hover(c, base_border=dt.BORDER, hover_border=color)
            dt.fade_in(c)

            top = ctk.CTkFrame(c, fg_color="transparent")
            top.pack(fill="x", padx=18, pady=(18, 0))
            ctk.CTkLabel(top, text=icon_text, font=dt.FONT_ICON_LG, text_color=color).pack(side="left")
            dot = ctk.CTkLabel(top, text="\u25CF", font=(dt.FONT_FAMILY, 10), text_color=color)
            dot.pack(side="right")

            num_lbl = ctk.CTkLabel(c, text="0", font=dt.FONT_STAT, text_color=dt.TEXT, anchor="w")
            num_lbl.pack(anchor="w", padx=18, pady=(6, 0))
            dt.animate_count(num_lbl, value)

            ctk.CTkLabel(c, text=label, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         anchor="w").pack(anchor="w", padx=18, pady=(0, 18))
        return wrap

    # -- Quick actions ------------------------------------------------
    def _build_quick_actions(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        dt.section_title(wrap, "Quick Actions", "Jump straight to what you need").pack(anchor="w", pady=(0, 12))

        grid = ctk.CTkFrame(wrap, fg_color="transparent")
        grid.pack(fill="x")
        for c in range(3):
            grid.grid_columnconfigure(c, weight=1)

        actions = [
            ("\U0001F4DD", "Report Complaint", "File a new civic issue", "File Complaint"),
            ("\U0001F4CD", "Track Complaint", "Check status updates", "My Complaints"),
            ("\U0001F916", "AI Assistant", "Ask CivicAI anything", "AI Chatbot"),
            ("\U0001F3DB\uFE0F", "Government Schemes", "Explore benefits", "Government Schemes"),
            ("\U0001F6A8", "Emergency SOS", "Urgent helpline numbers", "Emergency Numbers"),
            ("\U0001F3E2", "Nearby Offices", "Find government offices", "Nearby Offices"),
        ]
        for i, (icon_text, title, subtitle, target_tab) in enumerate(actions):
            card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER, height=132)
            card.grid(row=i // 3, column=i % 3, sticky="nsew",
                      padx=(0 if i % 3 == 0 else 8, 0), pady=(0 if i < 3 else 12, 0))
            card.grid_propagate(False)
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT,
                          base_fg=dt.CARD, hover_fg=dt.CARD_HOVER)
            dt.fade_in(card)

            ctk.CTkLabel(card, text=icon_text, font=dt.FONT_ICON_XL, text_color=dt.ACCENT).pack(pady=(18, 4))
            ctk.CTkLabel(card, text=title, font=dt.FONT_BODY_BOLD, text_color=dt.TEXT).pack()
            ctk.CTkLabel(card, text=subtitle, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(pady=(2, 0))

            # Make the whole card (and its labels) clickable, not just
            # one child widget - a nicer big-tap-target UX.
            for w in (card, *card.winfo_children()):
                w.bind("<Button-1>", lambda _e, t=target_tab: self.tabview.set(t))
                try:
                    w.configure(cursor="hand2")
                except Exception:
                    pass
        return wrap

    # -- Recent complaints ------------------------------------------------
    def _build_recent_complaints_card(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        header_row = ctk.CTkFrame(wrap, fg_color="transparent")
        header_row.pack(fill="x", pady=(0, 12))
        dt.section_title(header_row, "Recent Complaints", "Your last few filed issues").pack(side="left")
        dt.ghost_button(header_row, "View All", width=110, height=34,
                         command=lambda: self.tabview.set("My Complaints")).pack(side="right")

        c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)

        stats = self._dashboard_stats()
        complaints = stats["complaints"][:5]

        if not complaints:
            ctk.CTkLabel(c, text="You haven't filed any complaints yet.",
                         font=dt.FONT_BODY, text_color=dt.TEXT_MUTED).pack(pady=28)
            dt.solid_button(c, "Report Your First Complaint",
                             command=lambda: self.tabview.set("File Complaint")).pack(pady=(0, 22))
            return wrap

        cols = ("Complaint", "Category", "Date", "Status", "")
        col_weights = (3, 2, 2, 2, 1)
        header = ctk.CTkFrame(c, fg_color=dt.CARD_ALT, corner_radius=0)
        header.pack(fill="x", padx=1, pady=(1, 0))
        for i, w in enumerate(col_weights):
            header.grid_columnconfigure(i, weight=w)
        for i, name in enumerate(cols):
            ctk.CTkLabel(header, text=name, font=dt.FONT_SMALL_BOLD, text_color=dt.TEXT_MUTED,
                         anchor="w").grid(row=0, column=i, sticky="w", padx=14, pady=10)

        for c_row in complaints:
            row_frame = ctk.CTkFrame(c, fg_color="transparent")
            row_frame.pack(fill="x", padx=1)
            for i, w in enumerate(col_weights):
                row_frame.grid_columnconfigure(i, weight=w)

            title_text = c_row.get("ai_title") or c_row.get("category") or "Complaint"
            ctk.CTkLabel(row_frame, text=title_text, font=dt.FONT_BODY, text_color=dt.TEXT,
                         anchor="w").grid(row=0, column=0, sticky="w", padx=14, pady=10)
            ctk.CTkLabel(row_frame, text=c_row.get("category", "\u2014"), font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED, anchor="w").grid(row=0, column=1, sticky="w", padx=14)
            ctk.CTkLabel(row_frame, text=str(c_row.get("created_at", "\u2014"))[:16], font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED, anchor="w").grid(row=0, column=2, sticky="w", padx=14)

            status = c_row.get("status", "Received")
            dt.pill(row_frame, status, bg=dt.status_color(status)).grid(
                row=0, column=3, sticky="w", padx=14, pady=6)

            dt.ghost_button(row_frame, "View", width=70, height=30,
                             command=lambda: self.tabview.set("My Complaints")).grid(
                row=0, column=4, sticky="e", padx=14, pady=6)

            divider = ctk.CTkFrame(c, height=1, fg_color=dt.BORDER)
            divider.pack(fill="x", padx=14)
        ctk.CTkFrame(c, height=6, fg_color="transparent").pack()
        return wrap

    # -- Live weather preview ----------------------------------------------
    def _build_weather_preview_card(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        header_row = ctk.CTkFrame(wrap, fg_color="transparent")
        header_row.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(header_row, text="\U0001F326\uFE0F", font=(dt.FONT_FAMILY, 16),
                     fg_color=dt.ACCENT_SOFT, text_color=dt.ACCENT,
                     width=34, height=34, corner_radius=dt.RADIUS_SM).pack(side="left", padx=(0, 10))
        dt.section_title(header_row, "Live Weather", "Palani conditions right now").pack(side="left")

        c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)

        cached = self._get_cached_weather() or {}
        row_frame = ctk.CTkFrame(c, fg_color="transparent")
        row_frame.pack(fill="x", padx=18, pady=18)
        for i in range(3):
            row_frame.grid_columnconfigure(i, weight=1)

        disaster_row = get_db().fetch_one("SELECT * FROM disaster_status WHERE id = 1")
        disaster_status = (disaster_row["status"] if disaster_row else "NORMAL") or "NORMAL"
        disaster_info = config.DISASTER_STATUS_LEVELS.get(
            disaster_status, config.DISASTER_STATUS_LEVELS["NORMAL"])

        metrics = [
            ("\U0001F321", "Temperature", self._fmt(cached.get("temperature_c"), "\u00b0C")),
            ("\U0001F4A7", "Humidity", self._fmt(cached.get("humidity_pct"), "%")),
            ("\U0001F32C", "Wind Speed", self._fmt(cached.get("wind_speed_kmh"), " km/h")),
            ("\U0001F327", "Rain Chance", self._fmt(cached.get("rain_chance_pct"), "%")),
            ("\U0001F324", "UV Index", self._fmt(cached.get("uv_index"), "")),
            ("\U0001F6E1\uFE0F", "Disaster Status", disaster_info["label"]),
        ]
        for i, (icon_text, label, value) in enumerate(metrics):
            cell = dt.card(row_frame, radius=dt.RADIUS_SM, fg_color=dt.CARD_ALT, border_color=dt.BORDER)
            cell.grid(row=i // 3, column=i % 3, sticky="nsew", padx=6, pady=6)
            dt.bind_hover(cell, base_border=dt.BORDER, hover_border=dt.ACCENT)
            ctk.CTkLabel(cell, text=icon_text, font=(dt.FONT_FAMILY, 16), text_color=dt.ACCENT,
                         fg_color=dt.ACCENT_SOFT, corner_radius=15, width=30, height=30).pack(pady=(12, 4))
            ctk.CTkLabel(cell, text=str(value), font=dt.FONT_BODY_BOLD, text_color=dt.TEXT).pack()
            ctk.CTkLabel(cell, text=label, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED).pack(pady=(0, 12))

        ctk.CTkLabel(c, text=f"Last Updated: {self._format_timestamp(cached.get('updated_at'))}",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_FAINT).pack(anchor="w", padx=18)
        dt.ghost_button(c, "View Full Weather & Map", width=210, height=36,
                         command=lambda: self.tabview.set("Disaster Alerts")).pack(anchor="w", padx=18, pady=(10, 18))
        return wrap

    # -- Palani map preview -------------------------------------------------
    def _build_map_preview_card(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        # Reuses the EXISTING map implementation unmodified - _build_palani_map
        # already renders its own title card + live map card, matching the
        # rest of the Dashboard tab.
        self._build_palani_map(wrap)
        return wrap

    # -- AI Assistant preview -----------------------------------------------
    def _build_ai_assistant_card(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        dt.section_title(wrap, "AI Assistant", "Powered by the CivicAI chatbot").pack(anchor="w", pady=(0, 12))

        c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)

        top = ctk.CTkFrame(c, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=(18, 6))
        ctk.CTkLabel(top, text="\U0001F916", font=dt.FONT_ICON_XL, text_color=dt.ACCENT).pack(side="left", padx=(0, 12))
        greet_col = ctk.CTkFrame(top, fg_color="transparent")
        greet_col.pack(side="left")
        ctk.CTkLabel(greet_col, text="Hi, I'm your CivicAI Assistant", font=dt.FONT_BODY_BOLD,
                     text_color=dt.TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(greet_col, text="Ask about complaints, schemes, alerts or offices.",
                     font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, anchor="w").pack(anchor="w")

        suggestions = ["Track my complaint", "Show government schemes",
                       "Any disaster alerts?", "Emergency numbers"]
        sugg_row = ctk.CTkFrame(c, fg_color="transparent")
        sugg_row.pack(fill="x", padx=20, pady=(6, 14))

        def ask(text):
            self.tabview.set("AI Chatbot")
            self.chat_entry.delete(0, "end")
            self.chat_entry.insert(0, text)
            self._send_chat_message()

        for s in suggestions:
            dt.ghost_button(sugg_row, s, width=170, height=32,
                             command=lambda t=s: ask(t)).pack(side="left", padx=(0, 8))

        ask_row = ctk.CTkFrame(c, fg_color="transparent")
        ask_row.pack(fill="x", padx=20, pady=(0, 20))
        entry = ctk.CTkEntry(ask_row, placeholder_text="Type a question for CivicAI...",
                              fg_color=dt.CARD_ALT, border_color=dt.BORDER, text_color=dt.TEXT,
                              height=40)
        entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        entry.bind("<Return>", lambda _e: ask(entry.get().strip()) if entry.get().strip() else None)
        dt.solid_button(ask_row, "Ask AI", width=110, height=40,
                         command=lambda: ask(entry.get().strip()) if entry.get().strip() else None
                         ).pack(side="left")
        return wrap

    # -- Government schemes preview ------------------------------------
    def _build_schemes_preview_card(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        header_row = ctk.CTkFrame(wrap, fg_color="transparent")
        header_row.pack(fill="x", pady=(0, 12))
        dt.section_title(header_row, "Government Schemes", "Benefits you may be eligible for").pack(side="left")
        dt.ghost_button(header_row, "View All", width=110, height=34,
                         command=lambda: self.tabview.set("Government Schemes")).pack(side="right")

        grid = ctk.CTkFrame(wrap, fg_color="transparent")
        grid.pack(fill="x")
        for i in range(2):
            grid.grid_columnconfigure(i, weight=1)

        rows = get_db().fetch_all("SELECT * FROM schemes ORDER BY category")[:4]
        if not rows:
            ctk.CTkLabel(grid, text="No Government Schemes Available", font=dt.FONT_BODY,
                         text_color=dt.TEXT_MUTED).grid(row=0, column=0, columnspan=2, pady=20)
            return wrap

        for i, r in enumerate(rows):
            card = dt.card(grid, fg_color=dt.CARD, border_color=dt.BORDER)
            card.grid(row=i // 2, column=i % 2, sticky="nsew",
                      padx=(0 if i % 2 == 0 else 8, 0), pady=(0 if i < 2 else 10, 0))
            dt.bind_hover(card, base_border=dt.BORDER, hover_border=dt.ACCENT)
            dt.fade_in(card)

            head = ctk.CTkFrame(card, fg_color="transparent")
            head.pack(fill="x", padx=16, pady=(14, 4))
            ctk.CTkLabel(head, text="\U0001F3DB\uFE0F", font=(dt.FONT_FAMILY, 20)).pack(side="left", padx=(0, 8))
            ctk.CTkLabel(head, text=r["name"], font=dt.FONT_BODY_BOLD, text_color=dt.TEXT,
                         anchor="w", wraplength=260).pack(side="left")

            desc = (r["benefits"] or r["eligibility"] or "")
            short_desc = (desc[:90] + "...") if len(desc) > 90 else desc
            ctk.CTkLabel(card, text=short_desc, font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED,
                         anchor="w", justify="left", wraplength=280).pack(anchor="w", padx=16, pady=(0, 10))
            dt.ghost_button(card, "View", width=90, height=30,
                             command=lambda: self.tabview.set("Government Schemes")).pack(
                anchor="e", padx=16, pady=(0, 14))
        return wrap

    # -- Analytics ----------------------------------------------------------
    def _build_analytics_card(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        dt.section_title(wrap, "Analytics", "Your complaint resolution breakdown").pack(anchor="w", pady=(0, 12))

        c = dt.card(wrap, fg_color=dt.CARD, border_color=dt.BORDER)
        c.pack(fill="both", expand=True)
        dt.fade_in(c)

        stats = self._dashboard_stats()
        total = max(stats["total"], 1)
        rows = [
            ("Resolved", stats["resolved"], dt.SUCCESS),
            ("In Progress", stats["in_progress"], "#FB923C"),
            ("Pending", stats["pending"], dt.WARNING),
        ]

        body = ctk.CTkFrame(c, fg_color="transparent")
        body.pack(fill="x", padx=20, pady=20)
        for label, value, color in rows:
            pct = value / total if stats["total"] else 0.0
            line = ctk.CTkFrame(body, fg_color="transparent")
            line.pack(fill="x", pady=8)
            top_row = ctk.CTkFrame(line, fg_color="transparent")
            top_row.pack(fill="x")
            ctk.CTkLabel(top_row, text=label, font=dt.FONT_BODY_BOLD, text_color=dt.TEXT,
                         anchor="w").pack(side="left")
            pct_lbl = ctk.CTkLabel(top_row, text="0%", font=dt.FONT_BODY_BOLD, text_color=color, anchor="e")
            pct_lbl.pack(side="right")

            bar = ctk.CTkProgressBar(line, height=12, corner_radius=6, progress_color=color,
                                      fg_color=dt.CARD_ALT)
            bar.pack(fill="x", pady=(6, 0))
            bar.set(0)
            dt.animate_progress(bar, pct)

            def _tick_pct(lbl=pct_lbl, target=round(pct * 100)):
                lbl.configure(text=f"{target}%")
            line.after(820, _tick_pct)
        return wrap

    # -- Footer ---------------------------------------------------------
    def _build_dashboard_footer(self, parent):
        wrap = dt.card(parent, fg_color=dt.CARD_ALT, border_color=dt.BORDER, radius=dt.RADIUS_SM)
        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=14)
        ctk.CTkLabel(row, text=f"{config.APP_NAME} v{config.APP_VERSION}", font=dt.FONT_SMALL,
                     text_color=dt.TEXT_MUTED).pack(side="left")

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
