"""
registration_screen.py
------------------------
Citizen self-registration form. On success:
  1. A unique User/Citizen ID is generated.
  2. The record is stored in SQLite (password hashed).
  3. A welcome email is sent to the citizen's registered email (real Gmail
     SMTP send, or simulated if not configured - see utils/email_service.py).
  4. A registration notification email is sent to the administrator.

UI/UX REDESIGN ONLY - RIGHT-SIDE REBUILT FROM SCRATCH (v3, premium
glassmorphism edition)
============================================================================
The right-side registration UI (everything inside the registration card)
was rebuilt from scratch as a dark glassmorphism card (#161B2E, glowing
blue border, soft outer halo) to match the redesigned Login screen 1:1.
The LEFT brand panel (logo, title, subtitle, feature cards, stats,
animated gradient/skyline background) is copied verbatim from
login_screen.py so both screens are visually identical, per spec.

Nothing below alters the database, authentication, or navigation logic:

  - RegistrationScreen(master, on_registered, on_go_login, on_go_home)
    keeps its exact constructor signature.
  - self.entries["full_name"/"email"/"mobile"/"password"/"confirm_password"]
    all still exist as CTkEntry widgets.
  - self._handle_register() drives the CITIZEN signup path through the
    exact same, unmodified functions as before, in the exact same order:
        validate_registration_form(data)  ->  User.register(...)  ->
        send_registration_email(...)      ->  send_admin_registration_email(...)
    with the exact same messagebox copy and the exact same
    self.on_registered() hand-off.
  - config.py, models/user.py, models/officer.py, utils/validators.py and
    utils/email_service.py are untouched.

IMPORTANT - Citizen-only registration:
Only Citizens may self-register from this page. Officer accounts are
never created here - they are created exclusively by an Administrator
from the Admin Dashboard (Officer.create(), which also requires a
mandatory "department" field that this form never collected). The
Citizen/Officer role selector that used to sit above the form has been
removed; submitting this form always runs the original, unmodified
Citizen registration pipeline. The Login screen is unaffected and still
offers Citizen Login, Officer Login and Admin Login - an Officer can log
in as soon as an Admin has created their account.
"""

import math
import random
from datetime import datetime

import tkinter as tk
import customtkinter as ctk
from tkinter import messagebox
from PIL import Image, ImageDraw, ImageFilter, ImageTk

import config
from gui import styles
from models.user import User
from utils.validators import validate_registration_form, is_valid_email, is_valid_mobile
from utils.email_service import send_registration_email, send_admin_registration_email

# ============================================================================
# PALETTE - identical royal-blue gradient used by the Login screen, kept
# local to this file so the two screens never drift visually apart.
# ============================================================================
_BG_TOP = (7, 20, 42)        # #07142A
_BG_MID = (11, 31, 79)       # #0B1F4F
_BG_BOTTOM = (14, 78, 255)   # #0E4EFF

_BTN_START = (37, 99, 235)   # #2563EB
_BTN_END = (56, 189, 248)    # #38BDF8

_GLOW_CYAN = (110, 210, 255)
_GLOW_WHITE = (255, 255, 255)

_TEXT_SOFT = "#DCE9FF"
_TEXT_FAINT = "#9FB6E6"

FEATURES = [
    ("\U0001F4CD", "AI Complaint Assistant", "Report civic issues with AI-powered analysis."),
    ("\U0001F5FA", "Live Disaster Alerts", "Receive instant weather and disaster notifications."),
    ("\U0001F3DB", "Government Schemes", "Find schemes personalized for every citizen."),
]

STATS = [
    ("10000+", "Citizens"),
    ("5000+", "Resolved Complaints"),
    ("24x7", "AI Support"),
]


# ============================================================================
# PIXEL / IMAGE HELPERS (background gradient, glow blobs, skyline, buttons)
# - copied verbatim from login_screen.py so the backdrop is pixel-identical.
# ============================================================================
def _hex(rgb):
    r, g, b = [max(0, min(255, int(c))) for c in rgb[:3]]
    return f"#{r:02x}{g:02x}{b:02x}"


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp_color(c1, c2, t):
    return tuple(_lerp(c1[i], c2[i], t) for i in range(3))


def _tri_gradient_rgba(w, h, top, mid, bottom):
    """Fast vertical 3-stop gradient: build a 1px-wide column, then stretch."""
    w, h = max(int(w), 1), max(int(h), 1)
    col = Image.new("RGB", (1, h))
    px = col.load()
    half = max(h // 2, 1)
    for y in range(h):
        if y <= half:
            t = y / half
            px[0, y] = tuple(int(v) for v in _lerp_color(top, mid, t))
        else:
            t = (y - half) / max(h - half, 1)
            px[0, y] = tuple(int(v) for v in _lerp_color(mid, bottom, t))
    return col.resize((w, h)).convert("RGBA")


def _soft_blob(size, color, alpha):
    size = max(int(size), 2)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((size * 0.15, size * 0.15, size * 0.85, size * 0.85),
                                 fill=(*color, alpha))
    return img.filter(ImageFilter.GaussianBlur(size // 6))


def _glow_dot(diameter, color, alpha):
    img = Image.new("RGBA", (diameter * 3, diameter * 3), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((diameter, diameter, diameter * 2, diameter * 2),
                                 fill=(*color, alpha))
    return img.filter(ImageFilter.GaussianBlur(diameter / 3.2))


def _rounded_gradient(w, h, radius, c1, c2):
    """Horizontal rounded-rect gradient (used to fake a gradient CTkButton)."""
    w, h = max(int(w), 1), max(int(h), 1)
    col = Image.new("RGB", (w, 1))
    px = col.load()
    for x in range(w):
        px[x, 0] = tuple(int(v) for v in _lerp_color(c1, c2, x / max(w - 1, 1)))
    grad = col.resize((w, h)).convert("RGBA")
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    grad.putalpha(mask)
    return ctk.CTkImage(light_image=grad, dark_image=grad, size=(w, h))


# NOTE: the "Create Account" button used to bake its label directly into
# a PIL bitmap (via now-removed _load_bold_font()/_rounded_gradient_labeled()
# helpers) as a workaround for its real text not showing up. The actual
# bug was in how the CTkButton itself was constructed - see
# _build_gradient_button() below, which now builds a normal CTkButton
# with its own text/text_color/font so the label is always visible and no
# longer depends on drawing pixels into an image.


def _grid_overlay(img, alpha=14, spacing=46):
    """Very faint tech grid drawn straight onto the gradient."""
    w, h = img.size
    draw = ImageDraw.Draw(img, "RGBA")
    line_color = (*_GLOW_CYAN, alpha)
    for x in range(0, w, spacing):
        draw.line([(x, 0), (x, h)], fill=line_color, width=1)
    for y in range(0, h, spacing):
        draw.line([(0, y), (w, y)], fill=line_color, width=1)
    return img


def _wave_overlay(img, alpha=20):
    """Soft sine wave brushed across the panel for an abstract feel."""
    w, h = img.size
    draw = ImageDraw.Draw(img, "RGBA")
    for band in range(3):
        base_y = h * (0.30 + band * 0.22)
        amp = 14 + band * 6
        pts = []
        step = max(w // 60, 4)
        for x in range(0, w + step, step):
            y = base_y + math.sin((x / max(w, 1)) * math.tau * 1.4 + band) * amp
            pts.append((x, y))
        if len(pts) > 1:
            draw.line(pts, fill=(*_GLOW_CYAN, max(alpha - band * 4, 6)), width=2)
    return img


def _skyline_silhouette(w, h, color=(4, 12, 30), glow=_GLOW_CYAN):
    """Dark city skyline silhouette with a soft blue glow along the bottom
    edge of the left brand panel."""
    w = max(int(w), 1)
    base_h = max(int(h * 0.16), 40)
    img = Image.new("RGBA", (w, base_h + 20), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    rng = random.Random(7)  # deterministic skyline
    x = 0
    while x < w:
        bw = rng.randint(26, 54)
        bh = rng.randint(int(base_h * 0.35), base_h)
        top = base_h - bh
        draw.rectangle([x, top, x + bw, base_h], fill=(*color, 235))
        for wy in range(top + 6, base_h - 4, 10):
            for wx in range(x + 4, x + bw - 4, 8):
                if rng.random() < 0.35:
                    draw.rectangle([wx, wy, wx + 2, wy + 4], fill=(*glow, 120))
        x += bw + rng.randint(2, 6)
    glow_layer = img.filter(ImageFilter.GaussianBlur(6))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out = Image.alpha_composite(out, glow_layer)
    out = Image.alpha_composite(out, img)
    return out


def _shade(rgb, amount):
    """amount > 0 lightens, amount < 0 darkens."""
    if amount >= 0:
        target = (255, 255, 255)
    else:
        target = (0, 0, 0)
        amount = -amount
    return tuple(int(_lerp(rgb[i], target[i], amount)) for i in range(3))


def _hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


class RegistrationScreen(ctk.CTkFrame):
    # ------------------------------------------------------------------
    # RIGHT-SIDE GLASSMORPHISM PALETTE - identical tokens to the Login
    # card so both screens share one design language.
    # ------------------------------------------------------------------
    _CARD_BG = "#161B2E"           # dark glassmorphism card
    _CARD_BORDER_GLOW = "#3B82F6"  # bright blue glowing border
    _CARD_OUTER_GLOW = "#1E3A8A"   # dimmer outer halo ring
    _FIELD_BG = "#1F2740"          # input fill
    _FIELD_BORDER = "#33415C"      # thin default input border
    _FIELD_BORDER_FOCUS = "#3B82F6"
    _TEXT_ON_DARK = "#FFFFFF"
    _TEXT_MUTED_ON_DARK = "#B9C2D9"
    _TEXT_FAINT_ON_DARK = "#7C8AA8"
    _CHIP_BG = "#1F2740"
    _CHIP_HOVER = "#28324A"

    _STRENGTH_COLORS = {
        "weak": "#EF4444",
        "fair": "#F59E0B",
        "good": "#3B82F6",
        "strong": "#22C55E",
    }

    def __init__(self, master, on_registered, on_go_login, on_go_home):
        super().__init__(master, fg_color=_hex(_BG_TOP))
        self.on_registered = on_registered
        self.on_go_login = on_go_login
        self.on_go_home = on_go_home

        self.entries = {}

        self._after_ids = []
        self._image_refs = []
        self._bg_w, self._bg_h = 0, 0
        self._resize_job = None
        self._floats = []
        self._float_photo = None
        self._feature_cards = []

        self._build_ui()
        self._start_floating_glows()
        self._start_float_cards()
        self._start_entrance_animation()

    # ------------------------------------------------------------------
    # Lifecycle helpers (prevents animation timers firing after teardown)
    # ------------------------------------------------------------------
    def _track(self, after_id):
        self._after_ids.append(after_id)
        return after_id

    def _alive(self):
        return bool(self.winfo_exists())

    def destroy(self):
        for after_id in self._after_ids:
            try:
                self.after_cancel(after_id)
            except Exception:
                pass
        self._after_ids = []
        super().destroy()

    # ------------------------------------------------------------------
    # BUILD
    # ------------------------------------------------------------------
    def _build_ui(self):
        # ---- Full-window animated gradient backdrop --------------------
        self.canvas = tk.Canvas(self, bg=_hex(_BG_TOP), highlightthickness=0, bd=0)
        self.canvas.place(relx=0, rely=0, relwidth=1, relheight=1)

        start_w = max(config.WINDOW_WIDTH, 1200)
        start_h = max(config.WINDOW_HEIGHT, 720)
        self._rebuild_background(start_w, start_h)
        self.bind("<Configure>", self._on_configure)

        # ---- LEFT (50%): branding panel - identical to Login screen ----
        left = ctk.CTkFrame(self, fg_color="transparent")
        left.place(relx=0, rely=0, relwidth=0.5, relheight=1)
        self._build_brand_panel(left)

        # ---- RIGHT (50%): glass registration card -----------------------
        right = ctk.CTkFrame(self, fg_color="transparent")
        right.place(relx=0.5, rely=0, relwidth=0.5, relheight=1)
        self._build_registration_card(right)

    # ------------------------------------------------------------------
    # RESPONSIVE BACKDROP - identical to Login screen
    # ------------------------------------------------------------------
    def _on_configure(self, event):
        if event.widget is not self:
            return
        new_w, new_h = event.width, event.height
        if new_w < 50 or new_h < 50:
            return
        if abs(new_w - self._bg_w) < 6 and abs(new_h - self._bg_h) < 6:
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.after(120, lambda: self._rebuild_background(new_w, new_h))

    def _rebuild_background(self, w, h):
        self._resize_job = None
        if not self._alive():
            return
        self._bg_w, self._bg_h = w, h
        self.canvas.configure(width=w, height=h)

        bg = _tri_gradient_rgba(w, h, _BG_TOP, _BG_MID, _BG_BOTTOM)

        left_w = int(w * 0.5)
        left_panel = bg.crop((0, 0, left_w, h))
        left_panel = _grid_overlay(left_panel, alpha=12, spacing=48)
        left_panel = _wave_overlay(left_panel, alpha=18)
        bg.paste(left_panel, (0, 0))

        blob1 = _soft_blob(min(420, w * 0.32), _GLOW_CYAN, 30)
        bg.paste(blob1, (int(w * 0.30), int(-h * 0.08)), blob1)
        blob2 = _soft_blob(min(360, w * 0.28), _GLOW_WHITE, 16)
        bg.paste(blob2, (int(w * 0.80), int(h * 0.55)), blob2)
        blob3 = _soft_blob(min(300, w * 0.24), _GLOW_CYAN, 22)
        bg.paste(blob3, (int(-40), int(h * 0.68)), blob3)

        skyline = _skyline_silhouette(left_w, h)
        bg.alpha_composite(skyline, (0, h - skyline.height + 12))

        self._bg_pil = bg
        self._bg_photo = ImageTk.PhotoImage(bg)
        self.canvas.delete("bgimg")
        self.canvas.create_image(0, 0, anchor="nw", image=self._bg_photo, tags="bgimg")

        self._init_floats(w, h)

    def _init_floats(self, w, h):
        self.canvas.delete("floatdot")
        if self._float_photo is None:
            self._float_photo = ImageTk.PhotoImage(_glow_dot(20, _GLOW_WHITE, 70))
        self._floats = []
        for _ in range(9):
            x = random.uniform(0, w)
            y = random.uniform(0, h)
            item = self.canvas.create_image(x, y, image=self._float_photo, tags="floatdot")
            self._floats.append({
                "id": item, "x": x, "y": y, "t": random.uniform(0, math.tau),
                "speed": random.uniform(0.05, 0.13),
            })

    def _start_floating_glows(self):
        def tick():
            if not self._alive():
                return
            for f in self._floats:
                f["t"] += f["speed"] * 0.06
                nx = f["x"] + math.sin(f["t"]) * 0.18
                ny = f["y"] + math.cos(f["t"] * 0.7) * 0.14
                f["x"], f["y"] = nx, ny
                try:
                    self.canvas.coords(f["id"], f["x"], f["y"])
                except Exception:
                    return
            self._track(self.after(60, tick))
        tick()

    # ------------------------------------------------------------------
    # LEFT BRAND PANEL - identical content/layout to Login screen
    # (logo, title, tagline, feature cards, stats, background).
    # ------------------------------------------------------------------
    def _build_brand_panel(self, parent):
        inner = ctk.CTkFrame(parent, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=(50, 30), pady=(46, 30))

        top = ctk.CTkFrame(inner, fg_color="transparent")
        top.pack(anchor="w", fill="x")

        mark = ctk.CTkLabel(
            top, text=styles.icon("shield"), font=("Segoe UI Emoji", 30),
            text_color="white", fg_color="#12308A", width=64, height=64,
            corner_radius=32, border_width=1, border_color="#5B8DEF",
        )
        mark.pack(anchor="w", pady=(0, 18))
        self._logo_mark = mark

        title = ctk.CTkLabel(top, text=config.APP_NAME, font=("Segoe UI", 36, "bold"),
                              text_color=_hex(_BG_TOP), fg_color="transparent", anchor="w")
        title.pack(anchor="w")
        self._title_label = title

        subtitle = ctk.CTkLabel(
            top, text=config.APP_TAGLINE, font=("Segoe UI", 14),
            text_color=_hex(_BG_MID), fg_color="transparent", anchor="w",
            justify="left", wraplength=420,
        )
        subtitle.pack(anchor="w", pady=(8, 0), fill="x")
        self._subtitle_label = subtitle

        def _on_left_resize(event, label=subtitle):
            label.configure(wraplength=max(220, event.width - 20))
        parent.bind("<Configure>", _on_left_resize)

        # ---- stats row (packed BEFORE the expanding middle section) ----
        stats_row = ctk.CTkFrame(inner, fg_color="transparent")
        stats_row.pack(side="bottom", fill="x", pady=(14, 0))
        for i, (value, label) in enumerate(STATS):
            cell = ctk.CTkFrame(stats_row, fg_color="transparent")
            cell.pack(side="left", expand=True, fill="x")
            ctk.CTkLabel(cell, text=value, font=("Segoe UI", 20, "bold"),
                         text_color="white", fg_color="transparent").pack()
            ctk.CTkLabel(cell, text=label, font=("Segoe UI", 11),
                         text_color=_TEXT_FAINT, fg_color="transparent").pack()
            if i < len(STATS) - 1:
                ctk.CTkFrame(stats_row, width=1, fg_color="#3E63C2").pack(
                    side="left", fill="y", padx=4, pady=4)

        # ---- feature cards (vertically centered in leftover space) ----
        mid_wrap = ctk.CTkFrame(inner, fg_color="transparent")
        mid_wrap.pack(fill="both", expand=True)
        features_box = ctk.CTkFrame(mid_wrap, fg_color="transparent")
        features_box.pack(expand=True, fill="x", pady=(28, 10))

        self._feature_cards = []
        for icon_glyph, ftitle, fdesc in FEATURES:
            card = ctk.CTkFrame(features_box, corner_radius=16, fg_color="#0F2C7A",
                                 border_width=1, border_color="#3E63C2")
            card.pack(fill="x", pady=8)
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=14)
            ctk.CTkLabel(row, text=icon_glyph, font=("Segoe UI Emoji", 22),
                         text_color="white", fg_color="transparent", width=40).pack(side="left")
            text_col = ctk.CTkFrame(row, fg_color="transparent")
            text_col.pack(side="left", fill="x", expand=True, padx=(8, 0))
            ctk.CTkLabel(text_col, text=ftitle, font=("Segoe UI", 14, "bold"),
                         text_color="white", fg_color="transparent", anchor="w").pack(anchor="w")
            ctk.CTkLabel(text_col, text=fdesc, font=("Segoe UI", 11.5), wraplength=300,
                         text_color=_TEXT_SOFT, fg_color="transparent",
                         anchor="w", justify="left").pack(anchor="w", pady=(2, 0))
            self._feature_cards.append({"widget": card, "base_pady": 8, "t": random.uniform(0, math.tau)})

    def _start_float_cards(self):
        def tick():
            if not self._alive():
                return
            for entry in self._feature_cards:
                entry["t"] += 0.035
                offset = math.sin(entry["t"]) * 3
                try:
                    entry["widget"].pack_configure(pady=(int(entry["base_pady"] + offset),
                                                          int(entry["base_pady"] - offset)))
                except Exception:
                    return
            self._track(self.after(70, tick))
        self._track(self.after(300, tick))

    # ------------------------------------------------------------------
    # RIGHT: PREMIUM GLASSMORPHISM REGISTRATION CARD
    # ------------------------------------------------------------------
    def _build_registration_card(self, parent):
        for child in list(parent.winfo_children()):
            child.destroy()

        parent.grid_rowconfigure(0, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        stage = ctk.CTkFrame(parent, fg_color="transparent")
        stage.grid(row=0, column=0, sticky="nsew")
        stage.grid_rowconfigure(0, weight=1)
        stage.grid_columnconfigure(0, weight=1)

        card_w = 440

        wrapper = ctk.CTkFrame(stage, fg_color="transparent")
        wrapper.grid(row=0, column=0)  # stays centered on resize

        # ---- outer halo ring + glowing-border glass card ----
        outer_glow = ctk.CTkFrame(wrapper, corner_radius=30, fg_color=self._CARD_OUTER_GLOW)
        outer_glow.pack(padx=2, pady=2)

        card = ctk.CTkFrame(
            outer_glow, corner_radius=26, fg_color=self._CARD_BG,
            border_width=2, border_color=self._CARD_BORDER_GLOW,
            width=card_w,
        )
        card.pack(padx=4, pady=4)
        self._card = card

        # ---- Home link ----
        home_row = ctk.CTkFrame(card, fg_color="transparent")
        home_row.pack(fill="x", padx=28, pady=(16, 0))
        ctk.CTkButton(
            home_row, text=f"{styles.icon('back')}  Home", command=self.on_go_home,
            width=80, height=26, corner_radius=13, font=styles.FONT_SMALL,
            fg_color="transparent", hover_color=self._CHIP_HOVER,
            text_color=self._TEXT_MUTED_ON_DARK,
        ).pack(anchor="w")

        # Plain frame (fill="both", expand=True) instead of a scrollable
        # frame: with the tightened field heights/spacing below, the whole
        # form fits inside the card without needing to scroll, while every
        # widget still stays flush inside the card's own padding so nothing
        # can clip or overflow past its edges.
        body = ctk.CTkFrame(card, fg_color="transparent", width=card_w - 80)
        body.pack(fill="both", expand=True, padx=40, pady=(16, 20))

        field_w = card_w - 80

        # ---- title + subtitle ----
        ctk.CTkLabel(
            body, text="Create Your Account", font=("Segoe UI", 23, "bold"),
            text_color=self._TEXT_ON_DARK,
        ).pack(anchor="w", pady=(0, 3))
        ctk.CTkLabel(
            body, text=f"Join {config.APP_NAME} to report issues & access government services",
            font=("Segoe UI", 12.5), text_color=self._TEXT_MUTED_ON_DARK,
            wraplength=field_w, justify="left",
        ).pack(anchor="w", pady=(0, 14))

        # ---- Citizen-only registration notice --------------------------
        # Officer accounts can no longer be self-registered from this page
        # (see module docstring) - only Citizens can sign up here, so the
        # old Citizen/Officer role selector has been removed in favor of a
        # small static badge. Officer login still works once an Admin
        # creates the account from the Admin Dashboard.
        ctk.CTkLabel(
            body, text=f"{styles.icon('user')}  Citizen Registration",
            font=styles.FONT_SMALL, text_color=self._TEXT_FAINT_ON_DARK,
        ).pack(anchor="w", pady=(0, 14))

        # ---- Full Name ----
        self.entries["full_name"] = ctk.CTkEntry(
            body, placeholder_text=f"{styles.icon('user')}  Full Name",
            width=field_w, height=44, corner_radius=14, fg_color=self._FIELD_BG,
            border_width=1, border_color=self._FIELD_BORDER,
            text_color=self._TEXT_ON_DARK, placeholder_text_color=self._TEXT_FAINT_ON_DARK,
            font=styles.FONT_BODY,
        )
        self.entries["full_name"].pack(pady=5)
        self._add_focus_glow(self.entries["full_name"])

        # ---- Email Address ----
        self.entries["email"] = ctk.CTkEntry(
            body, placeholder_text="\u2709  Email Address",
            width=field_w, height=44, corner_radius=14, fg_color=self._FIELD_BG,
            border_width=1, border_color=self._FIELD_BORDER,
            text_color=self._TEXT_ON_DARK, placeholder_text_color=self._TEXT_FAINT_ON_DARK,
            font=styles.FONT_BODY,
        )
        self.entries["email"].pack(pady=5)
        self._add_focus_glow(self.entries["email"])

        # ---- Mobile Number ----
        self.entries["mobile"] = ctk.CTkEntry(
            body, placeholder_text=f"{styles.icon('phone')}  Mobile Number (10 digits)",
            width=field_w, height=44, corner_radius=14, fg_color=self._FIELD_BG,
            border_width=1, border_color=self._FIELD_BORDER,
            text_color=self._TEXT_ON_DARK, placeholder_text_color=self._TEXT_FAINT_ON_DARK,
            font=styles.FONT_BODY,
        )
        self.entries["mobile"].pack(pady=5)
        self._add_focus_glow(self.entries["mobile"])

        # ---- Password (with show/hide + strength meter) ----
        pw_container, self.entries["password"] = self._build_password_field(
            body, placeholder="Password (min 8 characters)", width=field_w, height=44,
        )
        pw_container.pack(pady=(5, 3))
        self._add_focus_glow(self.entries["password"])

        strength_wrap = ctk.CTkFrame(body, fg_color="transparent", width=field_w, height=20)
        strength_wrap.pack(fill="x", pady=(0, 4))
        strength_wrap.pack_propagate(False)
        self._strength_track = ctk.CTkFrame(strength_wrap, height=5, corner_radius=3,
                                             fg_color=self._FIELD_BORDER)
        self._strength_track.pack(fill="x", side="left", expand=True, pady=(2, 0))
        self._strength_bar = ctk.CTkFrame(self._strength_track, height=5, corner_radius=3,
                                           fg_color=self._FIELD_BORDER, width=0)
        self._strength_bar.place(relx=0, rely=0, relheight=1, relwidth=0.0)
        self._strength_label = ctk.CTkLabel(
            strength_wrap, text="", font=styles.FONT_SMALL, text_color=self._TEXT_FAINT_ON_DARK,
            width=64, anchor="e",
        )
        self._strength_label.pack(side="left", padx=(10, 0))
        self.entries["password"].bind("<KeyRelease>", self._on_password_keystroke, add="+")

        # ---- Confirm Password (with show/hide + live match check) ----
        cpw_container, self.entries["confirm_password"] = self._build_password_field(
            body, placeholder="Confirm Password", width=field_w, height=44,
        )
        cpw_container.pack(pady=(5, 3))
        self._add_focus_glow(self.entries["confirm_password"])

        self._match_label = ctk.CTkLabel(
            body, text="", font=styles.FONT_SMALL, text_color=self._TEXT_FAINT_ON_DARK, anchor="w",
        )
        self._match_label.pack(anchor="w", pady=(0, 3))
        self.entries["confirm_password"].bind("<KeyRelease>", self._on_confirm_keystroke, add="+")

        # ---- Create Account (blue gradient) ----
        self._register_btn = self._build_gradient_button(
            body, "Create Account", command=self._handle_register,
            width=field_w, height=46, corner_radius=16,
        )
        self._register_btn.pack(pady=(14, 8))

        # ---- Back to Login (outlined) - also the single, unambiguous
        #      entry point back to the Login screen; the shorter card no
        #      longer needs a second duplicate "Login" link underneath it ----
        ctk.CTkButton(
            body, text="Back to Login", command=self.on_go_login,
            width=field_w, height=46, corner_radius=14, font=styles.FONT_BUTTON_LG,
            fg_color="transparent", hover_color=self._CHIP_HOVER,
            border_width=1, border_color=self._CARD_BORDER_GLOW,
            text_color=self._TEXT_ON_DARK,
        ).pack(pady=(0, 6))

    # ------------------------------------------------------------------
    # Password field: plain dark CTkEntry + a show/hide eye-icon button
    # placed flush against its right edge. Returns (container, entry).
    # ------------------------------------------------------------------
    def _build_password_field(self, parent, placeholder, width, height):
        container = ctk.CTkFrame(parent, fg_color="transparent", width=width, height=height)
        container.pack_propagate(False)

        entry = ctk.CTkEntry(
            container, placeholder_text=placeholder, width=width, height=height,
            corner_radius=14, fg_color=self._FIELD_BG,
            border_width=1, border_color=self._FIELD_BORDER,
            text_color=self._TEXT_ON_DARK, placeholder_text_color=self._TEXT_FAINT_ON_DARK,
            font=styles.FONT_BODY, show="*",
        )
        entry.place(x=0, y=0)

        state = {"visible": False}

        def _toggle():
            state["visible"] = not state["visible"]
            entry.configure(show="" if state["visible"] else "*")
            toggle_btn.configure(text=styles.icon("eye_off") if state["visible"] else styles.icon("eye"))

        toggle_btn = ctk.CTkButton(
            container, text=styles.icon("eye"), width=32, height=32, corner_radius=16,
            fg_color="transparent", hover_color=self._CHIP_HOVER,
            text_color=self._TEXT_MUTED_ON_DARK, font=(styles.FONT_FAMILY, 13),
            command=_toggle,
        )
        toggle_btn.place(x=width - 40, y=(height - 32) // 2)
        return container, entry

    # ------------------------------------------------------------------
    def _add_focus_glow(self, entry):
        default_border = self._FIELD_BORDER

        def on_focus(_e=None):
            try:
                entry.configure(border_color=self._FIELD_BORDER_FOCUS, border_width=2)
            except Exception:
                pass

        def on_blur(_e=None):
            try:
                entry.configure(border_color=default_border, border_width=1)
            except Exception:
                pass

        entry.bind("<FocusIn>", on_focus, add="+")
        entry.bind("<FocusOut>", on_blur, add="+")

    def _build_gradient_button(self, parent, text, command, width, height, corner_radius=None):
        """Premium royal-blue call-to-action button.

        ROOT CAUSE OF THE INVISIBLE-TEXT BUG: this used to be built with
        text="" plus image=<gradient> and compound="center" - "center" is
        not a supported CTkButton compound value, so the button's own text
        layer never rendered, and the label was baked into the button's
        image as a workaround. That workaround (and the broken compound
        value) has been removed: this is now a plain CTkButton with a
        solid brand-blue fg_color/hover_color and a real text/text_color/
        font, exactly like every other button on this screen, so the
        label is always visible - with or without hovering - and never
        depends on drawing text into an image.
        """
        radius = corner_radius if corner_radius is not None else height // 2
        return ctk.CTkButton(
            parent, text=text, command=command,
            width=width, height=height, corner_radius=radius,
            fg_color=_hex(_BTN_START), hover_color=_hex(_shade(_BTN_START, -0.15)),
            text_color="white", font=styles.FONT_BUTTON_LG,
        )

    def _set_register_loading(self, loading):
        try:
            if loading:
                self._register_btn.configure(text="Creating Account...", state="disabled")
                self.update_idletasks()
            else:
                self._register_btn.configure(text="Create Account", state="normal")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # PASSWORD STRENGTH INDICATOR
    # ------------------------------------------------------------------
    def _password_strength(self, password):
        """Returns (fraction 0..1, label, color_hex). Pure UI feedback -
        does not replace the authoritative backend length check."""
        if not password:
            return 0.0, "", self._FIELD_BORDER

        score = 0
        if len(password) >= 8:
            score += 1
        if len(password) >= 12:
            score += 1
        if any(c.isupper() for c in password) and any(c.islower() for c in password):
            score += 1
        if any(c.isdigit() for c in password):
            score += 1
        if any(not c.isalnum() for c in password):
            score += 1

        if len(password) < 8:
            return 0.2, "Too Short", self._STRENGTH_COLORS["weak"]
        if score <= 2:
            return 0.4, "Weak", self._STRENGTH_COLORS["weak"]
        if score == 3:
            return 0.65, "Fair", self._STRENGTH_COLORS["fair"]
        if score == 4:
            return 0.85, "Good", self._STRENGTH_COLORS["good"]
        return 1.0, "Strong", self._STRENGTH_COLORS["strong"]

    def _on_password_keystroke(self, _event=None):
        password = self.entries["password"].get()
        fraction, label, color = self._password_strength(password)
        try:
            self._strength_bar.place_configure(relwidth=fraction)
            self._strength_bar.configure(fg_color=color if fraction else self._FIELD_BORDER)
            self._strength_label.configure(text=label, text_color=color if fraction else self._TEXT_FAINT_ON_DARK)
        except Exception:
            pass
        self._on_confirm_keystroke()

    def _on_confirm_keystroke(self, _event=None):
        password = self.entries["password"].get()
        confirm = self.entries["confirm_password"].get()
        try:
            if not confirm:
                self._match_label.configure(text="")
            elif password == confirm:
                self._match_label.configure(text=f"{styles.icon('check')} Passwords match",
                                             text_color=self._STRENGTH_COLORS["strong"])
            else:
                self._match_label.configure(text=f"{styles.icon('cross')} Passwords do not match",
                                             text_color=self._STRENGTH_COLORS["weak"])
        except Exception:
            pass

    # ------------------------------------------------------------------
    # ENTRANCE ANIMATION
    # ------------------------------------------------------------------
    def _start_entrance_animation(self):
        self._fade_text(self._title_label, _BG_TOP, (255, 255, 255), delay=80)
        self._fade_text(self._subtitle_label, _BG_TOP, _hex_to_rgb(_TEXT_SOFT), delay=140)

    def _fade_text(self, label, start_rgb, target_rgb, steps=12, interval=22, delay=0):
        def step(i):
            if not self._alive():
                return
            t = i / steps
            color = _hex(_lerp_color(start_rgb, target_rgb, t))
            try:
                label.configure(text_color=color)
            except Exception:
                return
            if i < steps:
                self._track(self.after(interval, lambda: step(i + 1)))
        self._track(self.after(delay, lambda: step(0)))

    # ------------------------------------------------------------------
    # REGISTRATION - the CITIZEN path calls the exact same, unmodified
    # backend functions as the original screen, in the exact same order.
    # ------------------------------------------------------------------
    def _handle_register(self):
        full_name = self.entries["full_name"].get().strip()
        email = self.entries["email"].get().strip()
        mobile = self.entries["mobile"].get().strip()
        password = self.entries["password"].get()
        confirm_password = self.entries["confirm_password"].get()

        # ---- friendly, UI-level checks (fast feedback before hitting
        #      the backend validators) ----
        if not full_name or not email or not mobile or not password or not confirm_password:
            messagebox.showwarning("Missing Details", "Please fill in every field before continuing.")
            return

        if not is_valid_email(email):
            messagebox.showerror("Invalid Email", "Please enter a valid email address (e.g. name@example.com).")
            return

        if not (mobile.isdigit() and len(mobile) == 10):
            messagebox.showerror("Invalid Mobile Number", "Please enter a valid 10-digit mobile number.")
            return

        if len(password) < 8:
            messagebox.showerror("Weak Password", "Password must be at least 8 characters long.")
            return

        if password != confirm_password:
            messagebox.showerror("Password Mismatch", "Password and Confirm Password do not match.")
            return

        # ---- CITIZEN path: unmodified backend pipeline (this page only
        #      ever creates Citizen accounts - Officer accounts are
        #      created exclusively from the Admin Dashboard) ----
        data = {
            "full_name": full_name,
            "mobile": mobile,
            "whatsapp": "",
            "email": email,
            "district": "Not Specified",
            "taluk": "Not Specified",
            "village_city": "Not Specified",
            "password": password,
            "confirm_password": confirm_password,
        }

        is_valid, errors = validate_registration_form(data)
        if not is_valid:
            messagebox.showerror("Invalid Details", "\n".join(errors))
            return

        self._set_register_loading(True)
        try:
            try:
                user = User.register(
                    full_name=data["full_name"], mobile=data["mobile"], whatsapp=data["whatsapp"],
                    email=data["email"], district=data["district"], taluk=data["taluk"],
                    village_city=data["village_city"], password=data["password"],
                )
            except ValueError as e:
                messagebox.showerror("Registration Failed", str(e))
                return
            except Exception as e:
                messagebox.showerror("Error", f"Unexpected error: {e}")
                return

            # Send the welcome email with the User ID (real Gmail SMTP send, or
            # simulated based on config.SMTP_ENABLED - see utils/email_service.py).
            registered_at = datetime.now().strftime("%d-%b-%Y %I:%M %p")
            email_sent = send_registration_email(
                user.email, user.full_name, user.user_id, data["password"], registered_at)

            # Notify the administrator of the new registration (does not block
            # citizen success feedback).
            send_admin_registration_email(user.full_name, user.mobile, user.email, user.user_id)

            if email_sent:
                messagebox.showinfo(
                    "Registration Successful",
                    f"Your User ID has been sent to your Gmail ({user.email}).\n\n"
                    f"Your Citizen ID is: {user.user_id}\n"
                    f"Please use this ID (or your email) with your password to log in.",
                )
            else:
                messagebox.showwarning(
                    "Registration Successful - Email Not Sent",
                    f"Your account was created successfully.\nYour Citizen ID is: {user.user_id}\n\n"
                    f"However, the confirmation email to {user.email} could not be sent right now "
                    f"(check your internet connection or the SMTP settings in config.py).\n"
                    f"You can still log in using this ID (or your email) with your password.",
                )
            self.on_registered()
        finally:
            self._set_register_loading(False)