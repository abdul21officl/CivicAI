"""
login_screen.py
-----------------
Role-based login. A segmented control lets the user pick which type
of account they are logging into (Citizen / Officer / Admin), and the
corresponding model's authenticate() method is used. This implements
the "Role Based Access" security requirement at the authentication
boundary itself.

UI/UX REDESIGN ONLY - RIGHT-SIDE REBUILT FROM SCRATCH (v2)
============================================================
The right-side login UI (everything inside the login card) was deleted
and rebuilt from scratch as a dark glassmorphism card (#161B2E, glowing
blue border, soft shadow ring) to fix the visual issues in the previous
frosted-glass version. The LEFT brand panel (logo, title, subtitle,
feature cards, stats, animated gradient/skyline background) is
untouched. Nothing below alters authentication, the database, or any
callback:

  - LoginScreen(master, on_login_success, on_go_register, on_go_home)
  - self.role_var, self.role_selector, self.identifier_entry,
    self.password_entry, self.register_link all still exist with the
    same meaning and are wired to the exact same handlers.
  - self._on_role_change(value) and self._handle_login() contain the
    exact same authentication calls, in the exact same order, with the
    exact same messagebox copy and the exact same
    on_login_success(account, role) hand-off as before. The only
    addition is a tiny "busy" UI state (button disabled + "Signing
    in..." label) wrapped around the unchanged logic so the premium
    button has something to animate - no authentication behaviour is
    altered.
"""

import math
import random

import tkinter as tk
import customtkinter as ctk
from tkinter import messagebox
from PIL import Image, ImageDraw, ImageFilter, ImageTk

import config
from gui import styles
from models.user import User
from models.officer import Officer

# ============================================================================
# PALETTE - premium royal-blue gradient, kept local to the login page only.
# ============================================================================
_BG_TOP = (7, 20, 42)        # #07142A
_BG_MID = (11, 31, 79)       # #0B1F4F
_BG_BOTTOM = (14, 78, 255)   # #0E4EFF

_BTN_START = (37, 99, 235)   # #2563EB
_BTN_END = (56, 189, 248)    # #38BDF8

_GLOW_CYAN = (110, 210, 255)
_GLOW_WHITE = (255, 255, 255)

_GLASS_CARD = "#FBFDFF"
_GLASS_BORDER = "#CFE3FF"
_GLASS_BORDER_FOCUS = "#42A5F5"

_TEXT_WHITE = "#FFFFFF"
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


def _glow_panel(w, h, radius, color, blur=28, opacity=130):
    """Soft colour-glow rounded rect used behind the glass card (border glow)."""
    pad = blur * 2
    w, h = max(int(w), 1), max(int(h), 1)
    img = Image.new("RGBA", (w + pad, h + pad), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle(
        (pad // 2, pad // 2, w + pad // 2, h + pad // 2), radius=radius, fill=(*color, opacity),
    )
    img = img.filter(ImageFilter.GaussianBlur(blur / 2))
    return ctk.CTkImage(light_image=img, dark_image=img, size=(w + pad, h + pad))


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


# NOTE: the "Login" button used to bake its label directly into a PIL
# bitmap (via now-removed _load_bold_font()/_rounded_gradient_labeled()
# helpers) as a workaround for its real text not showing up. The actual
# bug was in how the CTkButton itself was constructed - see
# _build_gradient_button() below, which now builds a normal CTkButton
# with its own text/text_color/font so the label is always visible and no
# longer depends on drawing pixels into an image.


def _grid_overlay(img, alpha=14, spacing=46):
    """Very faint tech grid drawn straight onto the gradient - abstract
    grid backdrop requested for the left brand panel."""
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
    """Dark city skyline silhouette with a soft blue glow, sat along the
    bottom edge of the left brand panel."""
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
        # a few lit windows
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


class LoginScreen(ctk.CTkFrame):
    def __init__(self, master, on_login_success, on_go_register, on_go_home):
        super().__init__(master, fg_color=_hex(_BG_TOP))
        self.on_login_success = on_login_success
        self.on_go_register = on_go_register
        self.on_go_home = on_go_home
        self.role_var = ctk.StringVar(value=config.ROLE_CITIZEN)

        self._after_ids = []
        self._image_refs = []
        self._bg_w, self._bg_h = 0, 0
        self._resize_job = None
        self._floats = []
        self._float_photo = None

        self._build_ui()
        self._start_floating_glows()
        self._start_float_cards()
        self._start_entrance_animation()

    # ------------------------------------------------------------------
    # Lifecycle helpers (mirrors the pattern used across the app's other
    # redesigned screens so animation timers never fire after teardown).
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
        # ---- Full-window animated gradient backdrop -------------------
        self.canvas = tk.Canvas(self, bg=_hex(_BG_TOP), highlightthickness=0, bd=0)
        self.canvas.place(relx=0, rely=0, relwidth=1, relheight=1)

        start_w = max(config.WINDOW_WIDTH, 1200)
        start_h = max(config.WINDOW_HEIGHT, 720)
        self._rebuild_background(start_w, start_h)
        self.bind("<Configure>", self._on_configure)

        # ---- LEFT (50%): branding panel --------------------------------
        left = ctk.CTkFrame(self, fg_color="transparent")
        left.place(relx=0, rely=0, relwidth=0.5, relheight=1)
        self._build_brand_panel(left)

        # ---- RIGHT (50%): glass login card ------------------------------
        right = ctk.CTkFrame(self, fg_color="transparent")
        right.place(relx=0.5, rely=0, relwidth=0.5, relheight=1)
        self._build_login_card(right)

    # ------------------------------------------------------------------
    # RESPONSIVE BACKDROP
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

        # subtle abstract wave/grid texture, confined to the left brand panel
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

        # dark city skyline silhouette along the bottom of the left panel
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
    # LEFT BRAND PANEL
    # ------------------------------------------------------------------
    def _build_brand_panel(self, parent):
        inner = ctk.CTkFrame(parent, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=(50, 30), pady=(46, 30))

        # ---- top: logo + title + subtitle ----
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

        # ---- bottom: stats row (packed BEFORE the expanding middle
        #      section below - Tk's packer carves parcels in packing
        #      order, so a side="bottom" widget must claim its space
        #      first or an earlier expand=True sibling consumes it all) ----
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

        # ---- middle: feature cards (vertically centered in leftover space,
        #      packed last so it absorbs whatever space remains) ----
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
    # RIGHT: LOGIN UI - REBUILT FROM SCRATCH (dark glassmorphism edition)
    # ------------------------------------------------------------------
    # Everything below only builds/styles WIDGETS. It does not call, wrap,
    # or alter any authentication/database logic - _handle_login() and
    # _on_role_change() (further down this file) are 100% untouched and
    # are simply wired up to the fresh widgets the same way they always
    # were: role_selector -> _on_role_change, identifier_entry/password_entry
    # -> _handle_login, register_link -> on_go_register.
    # ------------------------------------------------------------------
    _CARD_BG = "#161B2E"          # dark glassmorphism card
    _CARD_BORDER_GLOW = "#3B82F6"  # bright blue glowing border
    _CARD_OUTER_GLOW = "#1E3A8A"   # dimmer outer halo ring
    _FIELD_BG = "#1F2740"          # input fill (still dark, one step lighter than card)
    _FIELD_BORDER = "#33415C"      # thin default input border
    _FIELD_BORDER_FOCUS = "#3B82F6"
    _TEXT_ON_DARK = "#FFFFFF"
    _TEXT_MUTED_ON_DARK = "#B9C2D9"
    _TEXT_FAINT_ON_DARK = "#7C8AA8"
    _CHIP_BG = "#1F2740"
    _CHIP_HOVER = "#28324A"

    def _build_login_card(self, parent):
        # Rule 3: remove every existing widget on the right side before
        # building anything new.
        for child in list(parent.winfo_children()):
            child.destroy()

        # Fully responsive centering: a single grid cell that always
        # fills the right panel, with the card centered inside it. This
        # replaces the old fixed place()-with-live-blur-crop approach,
        # which is what caused the visual glitches.
        parent.grid_rowconfigure(0, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        stage = ctk.CTkFrame(parent, fg_color="transparent")
        stage.grid(row=0, column=0, sticky="nsew")
        stage.grid_rowconfigure(0, weight=1)
        stage.grid_columnconfigure(0, weight=1)

        card_w = 440  # identical to the Registration card for a matched glassmorphism look

        wrapper = ctk.CTkFrame(stage, fg_color="transparent")
        wrapper.grid(row=0, column=0)  # no sticky -> stays centered on resize

        # ---- outer glow ring (dim halo) + card with a bright blue
        #      glowing border - a simple, robust two-frame "glow" instead
        #      of a fragile live-blurred image crop ----
        outer_glow = ctk.CTkFrame(
            wrapper, corner_radius=30, fg_color=self._CARD_OUTER_GLOW,
        )
        outer_glow.pack(padx=2, pady=2)

        card = ctk.CTkFrame(
            outer_glow, corner_radius=26, fg_color=self._CARD_BG,
            border_width=2, border_color=self._CARD_BORDER_GLOW,
            width=card_w,
        )
        card.pack(padx=4, pady=4)
        self._card = card

        # ---- Home link (wires the untouched on_go_home callback) ----
        home_row = ctk.CTkFrame(card, fg_color="transparent")
        home_row.pack(fill="x", padx=28, pady=(16, 0))
        ctk.CTkButton(
            home_row, text=f"{styles.icon('back')}  Home", command=self.on_go_home,
            width=80, height=26, corner_radius=13, font=styles.FONT_SMALL,
            fg_color="transparent", hover_color=self._CHIP_HOVER,
            text_color=self._TEXT_MUTED_ON_DARK,
        ).pack(anchor="w")

        # ---- body: 40px padding on every side, per spec ----
        body = ctk.CTkFrame(card, fg_color="transparent", width=card_w - 80)
        body.pack(fill="both", expand=True, padx=40, pady=(16, 20))

        field_w = card_w - 80  # keeps every field flush with the 40px padding

        # ---- title + subtitle ----
        ctk.CTkLabel(
            body, text="Welcome Back!", font=("Segoe UI", 26, "bold"),
            text_color=self._TEXT_ON_DARK,
        ).pack(anchor="w", pady=(0, 4))
        ctk.CTkLabel(
            body, text=f"Sign in to continue to {config.APP_NAME}",
            font=("Segoe UI", 13), text_color=self._TEXT_MUTED_ON_DARK,
        ).pack(anchor="w", pady=(0, 22))

        # ---- role selector (segmented) - values/command/default UNCHANGED ----
        self.role_selector = ctk.CTkSegmentedButton(
            body, values=["Citizen", "Officer", "Admin"],
            command=self._on_role_change, height=40, corner_radius=20,
            fg_color=self._FIELD_BG, selected_color=_hex(_BTN_START),
            selected_hover_color=_hex(_shade(_BTN_START, -0.15)),
            unselected_color=self._FIELD_BG, unselected_hover_color=self._CHIP_HOVER,
            text_color=self._TEXT_MUTED_ON_DARK, font=styles.FONT_BODY_BOLD,
        )
        self.role_selector.set("Citizen")
        self.role_selector.pack(fill="x", pady=(0, 16))

        # ---- email field (built from scratch: plain CTkEntry, dark
        #      fill, thin blue-ish border, white text, glow on focus) ----
        self.identifier_entry = ctk.CTkEntry(
            body, placeholder_text="Email / User ID", width=field_w, height=44,
            corner_radius=14, fg_color=self._FIELD_BG,
            border_width=1, border_color=self._FIELD_BORDER,
            text_color=self._TEXT_ON_DARK, placeholder_text_color=self._TEXT_FAINT_ON_DARK,
            font=styles.FONT_BODY,
        )
        self.identifier_entry.pack(pady=6)
        self._add_focus_glow(self.identifier_entry)

        # ---- password field (built from scratch, with a real show/hide
        #      eye-icon toggle button placed flush inside the field) ----
        pw_container, self.password_entry = self._build_password_field(
            body, placeholder="Password", width=field_w, height=44,
        )
        pw_container.pack(pady=6)
        self._add_focus_glow(self.password_entry)

        # ---- remember me + forgot password ----
        opts_row = ctk.CTkFrame(body, fg_color="transparent")
        opts_row.pack(fill="x", pady=(8, 4))
        self._remember_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            opts_row, text="Remember Me", variable=self._remember_var,
            font=styles.FONT_SMALL, text_color=self._TEXT_MUTED_ON_DARK,
            checkbox_width=18, checkbox_height=18, corner_radius=4,
            fg_color=_hex(_BTN_START), hover_color=_hex(_shade(_BTN_START, -0.15)),
            border_color=self._FIELD_BORDER,
        ).pack(side="left")
        ctk.CTkButton(
            opts_row, text="Forgot Password?", command=self._show_forgot_password,
            fg_color="transparent", hover_color=self._CHIP_HOVER, width=130, height=24,
            text_color="#60A5FA", font=styles.FONT_SMALL,
        ).pack(side="right")

        # ---- premium gradient Login button (unchanged helper, still
        #      wired straight to the untouched _handle_login) ----
        self._login_btn = self._build_gradient_button(
            body, "Login", command=self._handle_login, width=field_w, height=46, corner_radius=16,
        )
        self._login_btn.pack(pady=(16, 12))

        # ---- OR divider ----
        divider_row = ctk.CTkFrame(body, fg_color="transparent")
        divider_row.pack(fill="x", pady=(0, 14))
        ctk.CTkFrame(divider_row, height=1, fg_color=self._FIELD_BORDER).pack(
            side="left", fill="x", expand=True, padx=(0, 10))
        ctk.CTkLabel(divider_row, text="OR", font=styles.FONT_SMALL,
                     text_color=self._TEXT_FAINT_ON_DARK).pack(side="left")
        ctk.CTkFrame(divider_row, height=1, fg_color=self._FIELD_BORDER).pack(
            side="left", fill="x", expand=True, padx=(10, 0))

        # ---- social / gov-id continue buttons: dark, thin blue border,
        #      clearly visible light text, soft hover glow ----
        ctk.CTkButton(
            body, text="G   Continue with Google",
            command=lambda: self._show_coming_soon("Google Sign-In"),
            width=field_w, height=46, corner_radius=14, font=styles.FONT_BODY_BOLD,
            fg_color=self._CHIP_BG, hover_color=self._CHIP_HOVER,
            border_width=1, border_color=self._FIELD_BORDER,
            text_color=self._TEXT_ON_DARK,
        ).pack(pady=5)
        ctk.CTkButton(
            body, text=f"{styles.icon('office')}   Continue with Government ID",
            command=lambda: self._show_coming_soon("Government ID Sign-In"),
            width=field_w, height=46, corner_radius=14, font=styles.FONT_BODY_BOLD,
            fg_color=self._CHIP_BG, hover_color=self._CHIP_HOVER,
            border_width=1, border_color=self._FIELD_BORDER,
            text_color=self._TEXT_ON_DARK,
        ).pack(pady=5)

        # ---- bottom: create account (kept as self.register_link so the
        #      existing _on_role_change pack()/pack_forget() logic works
        #      completely unchanged) ----
        register_row = ctk.CTkFrame(body, fg_color="transparent")
        ctk.CTkLabel(register_row, text="Don't have an account?", font=styles.FONT_SMALL,
                     text_color=self._TEXT_MUTED_ON_DARK).pack(side="left")
        ctk.CTkButton(
            register_row, text="Create Account", command=self.on_go_register,
            fg_color="transparent", hover_color=self._CHIP_HOVER, width=130, height=24,
            text_color="#60A5FA", font=(styles.FONT_FAMILY, 11, "bold"),
        ).pack(side="left", padx=(6, 0))
        register_row.pack(pady=(14, 0))
        self.register_link = register_row

    # ------------------------------------------------------------------
    # Password field built from scratch: a plain dark CTkEntry plus a
    # separate show/hide icon button placed flush against its right
    # edge. Returns (container_frame, entry) - same shape the rest of
    # the app expects from a password field.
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

    def _set_login_loading(self, loading):
        try:
            if loading:
                self._login_btn.configure(text="Signing in...", state="disabled")
                self.update_idletasks()
            else:
                self._login_btn.configure(text="Login", state="normal")
        except Exception:
            pass

    def _show_forgot_password(self):
        styles.show_toast(
            self, kind="info", title="Forgot Password",
            message="Please contact your administrator or use the Register flow to "
                    "recover access. Password self-reset is coming soon.",
        )

    def _show_coming_soon(self, feature_name):
        styles.show_toast(
            self, kind="info", title=feature_name,
            message=f"{feature_name} is coming soon. Please sign in with your "
                    f"{config.APP_NAME} credentials for now.",
        )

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
    # ROLE SWITCH - UNCHANGED LOGIC
    # ------------------------------------------------------------------
    def _on_role_change(self, value):
        self.role_var.set(value.lower())
        # Hide register link for officer/admin roles (created by Admin only).
        if value.lower() == "citizen":
            self.register_link.pack(pady=(8, 0))
        else:
            self.register_link.pack_forget()

    # ------------------------------------------------------------------
    # LOGIN - UNCHANGED AUTHENTICATION LOGIC (only a busy/loading UI
    # state has been wrapped around it for the premium button).
    # ------------------------------------------------------------------
    def _handle_login(self):
        identifier = self.identifier_entry.get().strip()
        password = self.password_entry.get().strip()

        if not identifier or not password:
            messagebox.showwarning("Missing Details", "Please enter both ID/Email and Password.")
            return

        role = self.role_var.get()
        self._set_login_loading(True)
        try:
            if role == "citizen":
                user = User.authenticate(identifier, password)
                if user is None or user.role != config.ROLE_CITIZEN:
                    messagebox.showerror("Login Failed", "Invalid Citizen credentials.")
                    return
                self.on_login_success(user, config.ROLE_CITIZEN)

            elif role == "officer":
                officer = Officer.authenticate(identifier, password)
                if officer is None:
                    messagebox.showerror("Login Failed", "Invalid Officer credentials.")
                    return
                self.on_login_success(officer, config.ROLE_OFFICER)

            else:  # admin
                user = User.authenticate(identifier, password)
                if user is None or user.role != config.ROLE_ADMIN:
                    messagebox.showerror("Login Failed", "Invalid Admin credentials.")
                    return
                self.on_login_success(user, config.ROLE_ADMIN)

        except Exception as e:
            messagebox.showerror("Error", f"Something went wrong during login: {e}")
        finally:
            self._set_login_loading(False)


def _hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
