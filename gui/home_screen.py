"""
home_screen.py
--------------
Public landing / "Welcome" screen shown before login - a premium,
SaaS-style opening page for CivicAI (hero + feature highlights on the
left, a floating glass sign-in card on the right).

UI/UX REDESIGN ONLY:
  - Public API is unchanged: HomeScreen(master, on_login, on_register).
  - Login goes through self.on_login(), Register goes through
    self.on_register() - exactly as before. No navigation, backend,
    database, email or chatbot code is touched by this file.
  - Everything below is purely decorative (colors, shapes, glow,
    layout, hover motion) built with Pillow + a single Tk canvas
    backdrop, with real CTk widgets placed on top of it using CTk's
    grid/pack geometry managers so the whole page is fully responsive:
    it fills the window at any size, keeps every element visible, and
    scrolls instead of clipping content on short windows.
"""

import math
import random

import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageTk

import config
from gui import styles

# ============================================================================
# PALETTE - Royal Blue -> Deep Navy backdrop, Sky Blue accent, frosted-glass
# cards. Kept local to this screen only - config.py / styles.py (shared by
# every other screen) are not touched.
# ============================================================================
_ROYAL_BLUE = (34, 64, 222)
_DEEP_NAVY = (7, 11, 30)
_SKY = (96, 200, 255)
_CYAN = (72, 224, 255)
_GLASS_FILL = "#1B2C57"
_GLASS_FILL_HOVER = "#22366A"
_GLASS_BORDER = "#3A4E86"
_GLASS_BORDER_HOVER = "#5EC6FF"
_TEXT_WHITE = "#FFFFFF"
_TEXT_SOFT = "#C7D0F0"
_TEXT_FAINT = "#8A93C4"

FEATURES = [
    ("\U0001F916", "AI Complaint Assistant", "Chat with our AI to file & classify civic issues instantly."),
    ("\U0001F6A8", "Disaster Alerts", "Real-time cyclone, flood & warning alerts for Palani."),
    ("\U0001F326", "Live Weather", "Up-to-the-minute conditions to help you plan ahead."),
    ("\U0001F3DB", "Government Schemes", "Discover schemes you're eligible for, in one place."),
    ("\U0001F3E5", "Nearby Government Services", "Find hospitals, offices & help points near you."),
    ("\U0001F4CD", "Palani Smart City Support", "Local, city-focused support built for Palani citizens."),
]


def _hex(rgb):
    r, g, b = [max(0, min(255, int(c))) for c in rgb[:3]]
    return f"#{r:02x}{g:02x}{b:02x}"


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp_color(c1, c2, t):
    return tuple(_lerp(c1[i], c2[i], t) for i in range(3))


def _gradient_color(t):
    t = max(0.0, min(1.0, t))
    return _lerp_color(_ROYAL_BLUE, _DEEP_NAVY, t)


def _vertical_gradient_rgba(w, h, c1, c2):
    strip = Image.new("RGB", (1, h))
    px = strip.load()
    for y in range(h):
        px[0, y] = tuple(int(v) for v in _lerp_color(c1, c2, y / max(h - 1, 1)))
    return strip.resize((w, h)).convert("RGBA")


def _vignette(w, h, strength=90):
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse((-w * 0.30, -h * 0.30, w * 1.30, h * 1.30), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(min(w, h) // 5))
    mask = ImageOps.invert(mask).point(lambda p: int(p * (strength / 255)))
    dark = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dark.putalpha(mask)
    return dark


def _soft_blob(size, color, alpha):
    size = max(int(size), 2)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((size * 0.15, size * 0.15, size * 0.85, size * 0.85),
                                 fill=(*color, alpha))
    return img.filter(ImageFilter.GaussianBlur(size // 6))


def _abstract_shape(w, h, color, alpha, angle=25):
    w, h = max(int(w), 2), max(int(h), 2)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((w * 0.1, h * 0.3, w * 0.9, h * 0.7),
                                           radius=min(w, h) // 3, fill=(*color, alpha))
    img = img.rotate(angle, expand=True, resample=Image.BICUBIC)
    return img.filter(ImageFilter.GaussianBlur(max(w, h) // 12))


def _glow_dot(diameter, color, alpha):
    img = Image.new("RGBA", (diameter * 3, diameter * 3), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse(
        (diameter, diameter, diameter * 2, diameter * 2), fill=(*color, alpha)
    )
    return img.filter(ImageFilter.GaussianBlur(diameter / 3.2))


class HomeScreen(ctk.CTkFrame):
    def __init__(self, master, on_login, on_register):
        super().__init__(master, fg_color=_hex(_DEEP_NAVY))
        self.on_login = on_login
        self.on_register = on_register

        self._after_ids = []
        self._photo_refs = []

        self._bg_w, self._bg_h = 0, 0
        self._resize_job = None
        self._floats = []
        self._glow_photo = None

        self._build_ui()
        self._start_floating_glows()
        self._start_entrance_animation()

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

    def _all_descendants(self, widget):
        kids = widget.winfo_children()
        out = list(kids)
        for k in kids:
            out += self._all_descendants(k)
        return out

    def _bind_hover(self, card, on_enter, on_leave, delay=60):
        state = {"job": None}

        def enter(_e=None):
            if state["job"] is not None:
                try:
                    self.after_cancel(state["job"])
                except Exception:
                    pass
                state["job"] = None
            on_enter()

        def leave(_e=None):
            def do_leave():
                state["job"] = None
                on_leave()
            state["job"] = self._track(self.after(delay, do_leave))

        for w in [card] + self._all_descendants(card):
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)

    # ------------------------------------------------------------------
    # BUILD
    # ------------------------------------------------------------------
    def _build_ui(self):
        # Overall page = 3 responsive rows: navbar (fixed) / scrollable
        # content (expands to fill all remaining space) / bottom bar
        # (fixed). This guarantees the whole page always fits inside the
        # window - short windows scroll the middle row instead of
        # clipping the bottom of the page.
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)
        self.grid_columnconfigure(0, weight=1)

        # ---- Backdrop: gradient + vignette + subtle abstract shapes ----
        # Drawn onto a plain tk.Canvas that always stretches to fill the
        # whole frame (relwidth/relheight=1) and is regenerated whenever
        # the window is resized, so it never looks stretched/blurry.
        self.canvas = tk.Canvas(self, bg=_hex(_DEEP_NAVY), highlightthickness=0, bd=0)
        self.canvas.place(relx=0, rely=0, relwidth=1, relheight=1)
        # Created before the navbar/content/bottom-bar widgets below, so it
        # is already stacked behind them by Tk's default stacking order -
        # no explicit lower() of the widget itself is needed.

        start_w = max(config.WINDOW_WIDTH, 1200)
        start_h = max(config.WINDOW_HEIGHT, 720)
        self._rebuild_background(start_w, start_h)
        self.bind("<Configure>", self._on_configure)

        # ---- Top navigation (fixed height, full width) -----------------
        self._build_navbar()

        # ---- Scrollable main content: left feature column + right
        #      sign-in card column, sized in responsive proportions so
        #      there is never unused blank space on either side. -------
        content = ctk.CTkScrollableFrame(self, fg_color="transparent")
        content.grid(row=1, column=0, sticky="nsew")
        content.grid_columnconfigure(0, weight=3)
        content.grid_columnconfigure(1, weight=2)
        content.grid_rowconfigure(0, weight=1)
        self._content = content

        left = ctk.CTkFrame(content, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(50, 20), pady=(28, 24))

        right = ctk.CTkFrame(content, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(20, 50), pady=(28, 24))

        self._build_hero(left)
        self._build_signin_card(right)

        # ---- Bottom bar (fixed, always visible, full width) ------------
        bottom = ctk.CTkLabel(
            self, text=f"Made with \u2764\uFE0F for Smart Citizens   \u2022   Version {config.APP_VERSION}",
            font=("Segoe UI", 11), text_color=_TEXT_FAINT, fg_color="transparent",
        )
        bottom.grid(row=2, column=0, sticky="ew", pady=(2, 10))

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
        # Debounce: only regenerate the (relatively expensive) gradient
        # artwork once the user has stopped dragging the window edge.
        self._resize_job = self.after(120, lambda: self._rebuild_background(new_w, new_h))

    def _rebuild_background(self, w, h):
        self._resize_job = None
        if not self._alive():
            return
        self._bg_w, self._bg_h = w, h
        self.canvas.configure(width=w, height=h)

        bg = _vertical_gradient_rgba(w, h, _ROYAL_BLUE, _DEEP_NAVY)
        shape1 = _abstract_shape(w * 0.55, h * 0.55, _SKY, 20, angle=18)
        bg.paste(shape1, (int(w * 0.42), int(-h * 0.12)), shape1)
        shape2 = _abstract_shape(w * 0.5, h * 0.45, (30, 40, 120), 60, angle=-16)
        bg.paste(shape2, (int(-w * 0.12), int(h * 0.55)), shape2)
        blob1 = _soft_blob(min(360, w * 0.3), _CYAN, 26)
        bg.paste(blob1, (int(w * 0.78), int(h * 0.06)), blob1)
        blob2 = _soft_blob(min(300, w * 0.26), _ROYAL_BLUE, 40)
        bg.paste(blob2, (int(-60), int(h * 0.62)), blob2)
        bg = Image.alpha_composite(bg, _vignette(w, h, strength=95))
        # hairline under the top nav
        ImageDraw.Draw(bg).line((0, 74, w, 74), fill=(255, 255, 255, 22), width=1)
        self._bg_photo = ImageTk.PhotoImage(bg)
        self.canvas.delete("bgimg")
        self.canvas.create_image(0, 0, anchor="nw", image=self._bg_photo, tags="bgimg")

        self._init_floats(w, h)

    def _init_floats(self, w, h):
        self.canvas.delete("floatdot")
        if self._glow_photo is None:
            self._glow_photo = ImageTk.PhotoImage(_glow_dot(26, _SKY, 60))
        self._floats = []
        for _ in range(7):
            x = random.uniform(0, w)
            y = random.uniform(90, max(h - 60, 91))
            item = self.canvas.create_image(x, y, image=self._glow_photo, tags="floatdot")
            self._floats.append({
                "id": item, "x": x, "y": y, "t": random.uniform(0, math.tau),
                "speed": random.uniform(0.05, 0.12),
            })

    # ------------------------------------------------------------------
    def _build_navbar(self):
        nav = ctk.CTkFrame(self, fg_color="transparent", height=74)
        nav.grid(row=0, column=0, sticky="ew")
        nav.grid_propagate(False)
        nav.pack_propagate(False)

        brand = ctk.CTkFrame(nav, fg_color="transparent")
        brand.pack(side="left", padx=40, pady=15)
        ctk.CTkLabel(brand, text=styles.icon("shield"), font=("Segoe UI Emoji", 20),
                     text_color="#60C8FF", fg_color="transparent").pack(side="left")
        ctk.CTkLabel(brand, text=f"  {config.APP_NAME}", font=("Segoe UI", 18, "bold"),
                     text_color=_TEXT_WHITE, fg_color="transparent").pack(side="left")

        links = ctk.CTkFrame(nav, fg_color="transparent")
        links.pack(side="right", padx=40, pady=15)

        def link_button(text, command=None):
            return ctk.CTkButton(
                links, text=text, command=command, width=76, height=32,
                corner_radius=16, font=("Segoe UI", 12), fg_color="transparent",
                hover_color="#213562", text_color=_TEXT_SOFT,
            )

        link_button("About", command=self._show_about).pack(side="left", padx=4)
        link_button("Features", command=self._highlight_features).pack(side="left", padx=4)
        ctk.CTkLabel(links, text=f"v{config.APP_VERSION}", font=("Segoe UI", 12),
                     text_color=_TEXT_FAINT, fg_color="transparent").pack(side="left", padx=10)
        link_button("Help", command=self._show_help).pack(side="left", padx=4)

    def _show_about(self):
        styles.show_toast(
            self, kind="info", title="About CivicAI",
            message=config.APP_TAGLINE + " - built to make reporting civic issues and "
                    "staying informed effortless for every citizen.",
        )

    def _show_help(self):
        styles.show_toast(
            self, kind="info", title="Need a hand?",
            message="Register a free account or log in to file complaints, track them, "
                    "and get local alerts. Use the buttons on the right to get started.",
        )

    def _highlight_features(self):
        for card in getattr(self, "_feature_cards", []):
            self._pulse_card(card)

    def _pulse_card(self, card):
        if not self._alive():
            return
        card.configure(fg_color=_GLASS_FILL_HOVER, border_color=_GLASS_BORDER_HOVER)
        self._track(self.after(650, lambda: card.configure(
            fg_color=_GLASS_FILL, border_color=_GLASS_BORDER) if self._alive() else None))

    # ------------------------------------------------------------------
    def _build_hero(self, parent):
        # Generous, breathing-room spacing between the brand mark, the
        # big wordmark and the subtitle so the subtitle is never clipped.
        mark = ctk.CTkLabel(parent, text=styles.icon("shield"), font=("Segoe UI Emoji", 26),
                             text_color="white", fg_color=_GLASS_FILL,
                             width=54, height=54, corner_radius=27,
                             border_width=1, border_color=_GLASS_BORDER)
        mark.pack(anchor="w", pady=(6, 20))
        self._hero_mark = mark

        title = ctk.CTkLabel(parent, text="CIVIC AI", font=("Segoe UI", 42, "bold"),
                              text_color=_hex(_gradient_color(0.15)), fg_color="transparent")
        title.pack(anchor="w", pady=(0, 14))
        self._hero_title = title

        tagline = ctk.CTkLabel(parent, text=config.APP_TAGLINE, font=("Segoe UI", 14),
                                text_color=_hex(_gradient_color(0.2)), fg_color="transparent",
                                anchor="w", justify="left", wraplength=520)
        tagline.pack(anchor="w", fill="x", pady=(0, 34))
        self._hero_tagline = tagline

        def _on_left_resize(event, label=tagline):
            label.configure(wraplength=max(260, event.width - 10))
        parent.bind("<Configure>", _on_left_resize)

        # ---- feature cards (2 responsive columns x 3 rows) -------------
        grid_frame = ctk.CTkFrame(parent, fg_color="transparent")
        grid_frame.pack(fill="both", expand=True)
        grid_frame.grid_columnconfigure(0, weight=1, uniform="feature_col", minsize=230)
        grid_frame.grid_columnconfigure(1, weight=1, uniform="feature_col", minsize=230)
        for r in range(3):
            grid_frame.grid_rowconfigure(r, weight=1, uniform="feature_row", minsize=90)

        self._feature_cards = []
        self._feature_entries = []
        for idx, (icon_glyph, title_text, desc) in enumerate(FEATURES):
            col = idx % 2
            row = idx // 2

            card = ctk.CTkFrame(grid_frame, corner_radius=16,
                                 fg_color=_GLASS_FILL, border_width=1, border_color=_GLASS_BORDER)
            card.grid(row=row, column=col, sticky="nsew", padx=10, pady=10)
            card.grid_propagate(False)
            card.pack_propagate(False)

            row_wrap = ctk.CTkFrame(card, fg_color="transparent")
            row_wrap.pack(fill="both", expand=True, padx=14, pady=12)
            icon_chip = ctk.CTkLabel(row_wrap, text=icon_glyph, font=("Segoe UI Emoji", 19),
                                      text_color="white", fg_color="#243B72",
                                      width=42, height=42, corner_radius=13)
            icon_chip.pack(side="left", padx=(0, 12))
            text_col = ctk.CTkFrame(row_wrap, fg_color="transparent")
            text_col.pack(side="left", fill="both", expand=True)
            title_lbl = ctk.CTkLabel(text_col, text=title_text, font=("Segoe UI", 13, "bold"),
                                      text_color=_TEXT_WHITE, anchor="w", fg_color="transparent")
            title_lbl.pack(anchor="w")
            desc_lbl = ctk.CTkLabel(text_col, text=desc, font=("Segoe UI", 10.5),
                                     text_color=_TEXT_SOFT, anchor="w", justify="left",
                                     wraplength=190, fg_color="transparent")
            desc_lbl.pack(anchor="w", pady=(2, 0))

            def _on_card_resize(event, label=desc_lbl):
                label.configure(wraplength=max(140, event.width - 90))
            card.bind("<Configure>", _on_card_resize)

            self._bind_hover(
                card,
                on_enter=lambda c=card: c.configure(fg_color=_GLASS_FILL_HOVER, border_color=_GLASS_BORDER_HOVER),
                on_leave=lambda c=card: c.configure(fg_color=_GLASS_FILL, border_color=_GLASS_BORDER),
            )
            self._feature_cards.append(card)
            self._feature_entries.append({
                "card": card,
                "children": [icon_chip, title_lbl, desc_lbl],
            })

    # ------------------------------------------------------------------
    def _build_signin_card(self, parent):
        # Vertically centred inside its responsive column so it always
        # sits nicely regardless of window height.
        parent.grid_rowconfigure(0, weight=1)
        parent.grid_rowconfigure(1, weight=0)
        parent.grid_rowconfigure(2, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        card_w, card_h = 360, 420
        card = ctk.CTkFrame(parent, width=card_w, height=card_h, corner_radius=24,
                             fg_color=_GLASS_FILL, border_width=1, border_color=_GLASS_BORDER)
        card.grid(row=1, column=0, pady=20)
        card.grid_propagate(False)
        card.pack_propagate(False)

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=32, pady=34)

        badge = ctk.CTkLabel(inner, text=f"{styles.icon('sparkle')}  Citizen Portal",
                              font=("Segoe UI", 11, "bold"), text_color="#60C8FF",
                              fg_color="#213562", corner_radius=999)
        badge.pack(anchor="w", ipadx=10, ipady=4)

        ctk.CTkLabel(inner, text="Welcome Back", font=("Segoe UI", 26, "bold"),
                     text_color=_TEXT_WHITE, fg_color="transparent").pack(anchor="w", pady=(18, 6))
        ctk.CTkLabel(
            inner, text="Sign in to report issues, track progress and get alerts - "
                        "or create a free account in under a minute.",
            font=("Segoe UI", 12), text_color=_TEXT_SOFT, fg_color="transparent",
            justify="left", wraplength=290,
        ).pack(anchor="w")

        btn_area = ctk.CTkFrame(inner, fg_color="transparent")
        btn_area.pack(fill="x", pady=(30, 0))

        login_btn = ctk.CTkButton(
            btn_area, text=f"{styles.icon('arrow_right')}  Login", command=self.on_login,
            width=290, height=52, corner_radius=26, font=("Segoe UI", 15, "bold"),
            fg_color=_hex(_ROYAL_BLUE), hover_color=_hex(_lerp_color(_ROYAL_BLUE, (255, 255, 255), 0.18)),
            text_color="white",
        )
        login_btn.pack(fill="x", pady=(0, 14))

        register_btn = ctk.CTkButton(
            btn_area, text="Create an Account", command=self.on_register,
            width=290, height=52, corner_radius=26, font=("Segoe UI", 14, "bold"),
            fg_color="transparent", hover_color="#213562", text_color="#60C8FF",
            border_width=1, border_color=_GLASS_BORDER_HOVER,
        )
        register_btn.pack(fill="x")

        divider = ctk.CTkFrame(inner, height=1, fg_color=_GLASS_BORDER)
        divider.pack(fill="x", pady=22)

        ctk.CTkLabel(
            inner, text=f"{styles.icon('shield')}  Trusted by Palani citizens for faster,"
                        " transparent civic support.",
            font=("Segoe UI", 10.5), text_color=_TEXT_FAINT, fg_color="transparent",
            justify="left", wraplength=290,
        ).pack(anchor="w")

        self._signin_card = card

    # ------------------------------------------------------------------
    # ANIMATIONS
    # ------------------------------------------------------------------
    def _start_floating_glows(self):
        def tick():
            if not self._alive():
                return
            for f in self._floats:
                f["t"] += f["speed"] * 0.06
                nx = f["x"] + math.sin(f["t"]) * 0.15
                ny = f["y"] + math.cos(f["t"] * 0.7) * 0.12 - 0.05
                f["x"], f["y"] = nx, ny
                if ny < 60:
                    f["y"] = max(self._bg_h - 60, 91)
                self.canvas.coords(f["id"], f["x"], f["y"])
            self._track(self.after(60, tick))
        tick()

    def _start_entrance_animation(self):
        # Gentle colour fade-in for the hero title and tagline (position
        # is owned by the responsive grid/pack layout, not fixed pixel
        # coordinates, so only colour is animated here).
        self._fade_text(self._hero_title, _gradient_color(0.15), _TEXT_WHITE, delay=90)
        self._fade_text(self._hero_tagline, _gradient_color(0.2), _TEXT_SOFT, delay=160)

    def _fade_text(self, label, start_rgb, target_rgb, steps=12, interval=24, delay=0):
        def step(i):
            if not self._alive():
                return
            t = i / steps
            color = _hex(_lerp_color(start_rgb, target_rgb if isinstance(target_rgb, tuple)
                                      else _hex_to_rgb(target_rgb), t))
            try:
                label.configure(text_color=color)
            except Exception:
                return
            if i < steps:
                self._track(self.after(interval, lambda: step(i + 1)))
        self._track(self.after(delay, lambda: step(0)))


def _hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
