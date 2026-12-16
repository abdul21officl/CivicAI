"""
splash_screen.py
-----------------
Premium animated app-launch screen (Instagram / Google / Zomato / Swiggy /
Microsoft style) shown for a couple of seconds when the app starts, then
automatically transitions to the Home Screen.

UI/UX REDESIGN ONLY:
  - Public API is unchanged: SplashScreen(master, on_finish).
  - The auto-advance timing is set to exactly 10 seconds, then
    self.on_finish() is called - nothing about *how* the app moves on
    has been touched, only the duration (previously 2.5s).
  - Everything below this point is purely decorative (colors, shapes,
    glow, particles, motion) built with Pillow + a single Tk canvas.
  - The backdrop is now built from the *real* current window size (not
    a hard-coded constant) and a debounced <Configure> handler rebuilds
    it whenever the window is resized/maximized, so the background,
    vignette and particle field always cover 100% of the window on any
    resolution/DPI setting, with the logo always perfectly re-centered
    and never stretched or distorted (it is redrawn at its fixed
    diameter, not scaled).
"""

import math
import random

import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageTk

import config
from gui import styles

# ============================================================================
# PALETTE - Royal Blue -> Deep Navy (local to this screen only, so no other
# screen's look & feel is affected).
# ============================================================================
_ROYAL_BLUE = (36, 66, 224)      # top of the backdrop gradient
_DEEP_NAVY = (6, 10, 28)         # bottom of the backdrop gradient
_CYAN = (60, 227, 255)           # progress / glow accent
_BLUE = (70, 104, 246)           # progress gradient start
_WHITE = (255, 255, 255)
_SOFT_GRAY = (196, 202, 232)
_FAINT_GRAY = (140, 146, 184)

DOTS = [".", "..", "..."]


def _hex(rgb):
    r, g, b = [max(0, min(255, int(c))) for c in rgb[:3]]
    return f"#{r:02x}{g:02x}{b:02x}"


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp_color(c1, c2, t):
    return tuple(_lerp(c1[i], c2[i], t) for i in range(3))


def _gradient_color(t):
    """Approximate backdrop color at vertical fraction t (0=top, 1=bottom)."""
    t = max(0.0, min(1.0, t))
    return _lerp_color(_ROYAL_BLUE, _DEEP_NAVY, t)


def _best_font(preferred):
    """Pick the first installed font family from `preferred`; falls back
    gracefully so the screen still looks premium without Poppins installed."""
    try:
        available = set(tkfont.families())
    except Exception:
        available = set()
    for name in preferred:
        if name in available:
            return name
    return "Segoe UI"


# ============================================================================
# IMAGE BUILDERS (Pillow) - all cached per-instance, built once.
# ============================================================================
def _vertical_gradient_rgba(w, h, c1, c2):
    strip = Image.new("RGB", (1, h))
    px = strip.load()
    for y in range(h):
        px[0, y] = tuple(int(v) for v in _lerp_color(c1, c2, y / max(h - 1, 1)))
    return strip.resize((w, h)).convert("RGBA")


def _vignette(w, h, strength=110):
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((-w * 0.30, -h * 0.30, w * 1.30, h * 1.30), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(min(w, h) // 5))
    mask = ImageOps.invert(mask).point(lambda p: int(p * (strength / 255)))
    dark = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dark.putalpha(mask)
    return dark


def _radial_glow(size, color, max_alpha):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((size * 0.22, size * 0.22, size * 0.78, size * 0.78),
                 fill=(*color, max_alpha))
    return img.filter(ImageFilter.GaussianBlur(size // 7))


def _glass_circle(diameter, alpha_frac=1.0):
    """A frosted glassmorphism circle with a soft glowing border."""
    pad = 26
    size = diameter + pad * 2
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cx = cy = size / 2
    r = diameter / 2

    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse(
        (cx - r - 9, cy - r - 9, cx + r + 9, cy + r + 9),
        fill=(*_CYAN, int(95 * alpha_frac)),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(9))
    img = Image.alpha_composite(img, glow)

    draw = ImageDraw.Draw(img)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r),
                 fill=(255, 255, 255, int(42 * alpha_frac)))
    draw.ellipse((cx - r, cy - r, cx + r, cy + r),
                 outline=(255, 255, 255, int(200 * alpha_frac)), width=2)
    # subtle inner highlight (top-left) for a glassy sheen
    draw.arc((cx - r + 4, cy - r + 4, cx + r - 4, cy + r - 4),
              start=200, end=340, fill=(255, 255, 255, int(120 * alpha_frac)), width=2)
    return img


def _soft_dot(diameter=8, color=_WHITE, alpha=170):
    img = Image.new("RGBA", (diameter * 3, diameter * 3), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse(
        (diameter, diameter, diameter * 2, diameter * 2), fill=(*color, alpha)
    )
    return img.filter(ImageFilter.GaussianBlur(diameter / 4))


def _rounded_rgba(w, h, radius, fill):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=fill)
    return img


def _rounded_gradient(w, h, radius, c1, c2):
    grad = Image.new("RGB", (w, 1))
    px = grad.load()
    for x in range(w):
        px[x, 0] = tuple(int(v) for v in _lerp_color(c1, c2, x / max(w - 1, 1)))
    grad = grad.resize((w, h)).convert("RGBA")
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    grad.putalpha(mask)
    return grad


def _glow_pad(img, pad, color, blur, alpha):
    """Return `img` centered on a larger transparent canvas with a soft
    blurred glow of `color` sitting behind it."""
    w, h = img.size
    size = (w + pad * 2, h + pad * 2)
    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle(
        (pad, pad, pad + w, pad + h), radius=h // 2, fill=(*color, alpha)
    )
    glow = glow.filter(ImageFilter.GaussianBlur(blur))
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out = Image.alpha_composite(out, glow)
    out.paste(img, (pad, pad), img)
    return out


# ============================================================================
# SPLASH SCREEN
# ============================================================================
class SplashScreen(ctk.CTkFrame):
    def __init__(self, master, on_finish):
        super().__init__(master, fg_color=_hex(_DEEP_NAVY))
        self.on_finish = on_finish

        self._after_ids = []
        self._closing = False
        self._photo_refs = []  # keep PhotoImage references alive
        self._resize_job = None
        self._bg_w = self._bg_h = None
        self._finish_after_id = None

        self._pick_fonts()

        # ------------------------------------------------------------------
        # ROOT-CAUSE FIX for the "black area on the right" bug:
        # `_switch_to()` in main.py constructs this frame *before* calling
        # `.pack(...)` on it, and this constructor can also run before the
        # root window has ever been mapped by the window manager (mainloop()
        # hasn't started yet). Querying the toplevel's real width/height at
        # that exact moment is unreliable across platforms/DPI settings -
        # it can return a stale/partial size, so the backdrop image used to
        # get baked at the wrong dimensions and only covered part of the
        # window (the rest showed the plain dark frame color = the "empty
        # black area").
        #
        # Fix: defer the actual build (and the 10s timer) to `after(1, ...)`
        # so it always runs once the event loop is live and this frame has
        # already been packed with its final, real size. Nothing about the
        # animations, colors, or duration changes - only *when* we first
        # measure the window.
        self.after(1, self._init_ui)

    def _init_ui(self):
        if not self._alive():
            return

        self._build_ui()

        self._start_particles()
        self._start_logo_intro()
        self._start_glow_pulse()
        self._start_progress_sweep()
        self._start_dots_loop()
        self._start_text_fades()

        # Note: live-resize handling is bound directly to the canvas
        # itself (see _build_ui/`self.canvas.bind("<Configure>", ...)`) -
        # every time the canvas is (re)built it re-binds to itself, so
        # this stays wired up across rebuilds without extra code here.
        # Using the canvas's own <Configure> (its true rendered size)
        # rather than the parent frame's avoids the off-by-a-few-px
        # mismatch that caused the black strip in the first place.

        # Extra safety net: on some platforms the window manager finishes
        # applying its *final* size a beat after the first frame is drawn
        # (e.g. DPI/scale correction, maximized-on-launch). Re-check shortly
        # after and self-heal via the same debounced `_rebuild` used for
        # manual resizes, in case the size changed but no <Configure> event
        # reached this frame.
        self._track(self.after(150, self._verify_full_coverage))

        # Auto-advance to Home Screen after exactly 10 seconds, starting
        # from the moment the splash is actually built/visible (not from
        # object construction). This timer is tracked separately from the
        # purely-decorative animation timers so a window resize (which
        # restarts the decorative animations, see _rebuild()) never resets
        # or cancels it.
        self._finish_after_id = self.after(10000, self._finish)

    def _verify_full_coverage(self):
        if not self._alive():
            return
        self.master.update_idletasks()
        w = self.master.winfo_width()
        h = self.master.winfo_height()
        if w < 100:
            w = self.master.winfo_screenwidth()
        if h < 100:
            h = self.master.winfo_screenheight()
        if (w, h) != (self._bg_w, self._bg_h):
            self._rebuild(w, h)

    # ------------------------------------------------------------------
    # SETUP
    # ------------------------------------------------------------------
    def _pick_fonts(self):
        title_family = _best_font(["Poppins ExtraBold", "Poppins SemiBold", "Poppins", "Segoe UI"])
        body_family = _best_font(["Poppins", "Poppins SemiBold", "Segoe UI"])
        self.f_title = (title_family, 34, "bold")
        self.f_subtitle = (body_family, 13)
        self.f_loading = (body_family, 12)
        self.f_version = (body_family, 10)
        self.f_footer = (body_family, 10)
        self.f_icon = ("Segoe UI Emoji", 40)

    def _track(self, after_id):
        self._after_ids.append(after_id)
        return after_id

    def _alive(self):
        return (not self._closing) and bool(self.winfo_exists())

    def _build_ui(self, w=None, h=None):
        self.update_idletasks()
        if w is None or h is None:
            # Get the REAL window size from the master window (never the
            # fixed config.WINDOW_WIDTH/HEIGHT constants - that's what
            # caused the blank gap on larger/maximized windows). Fall back
            # to the real screen size if the master hasn't been laid out
            # with a sane size yet.
            self.master.update_idletasks()
            w = self.master.winfo_width()
            h = self.master.winfo_height()
            if w < 100:
                w = self.master.winfo_screenwidth()
            if h < 100:
                h = self.master.winfo_screenheight()

        self.canvas = tk.Canvas(self, width=w, height=h, bg=_hex(_DEEP_NAVY),
                                 highlightthickness=0, bd=0)
        self.canvas.place(relx=0, rely=0, relwidth=1, relheight=1)

        # ------------------------------------------------------------------
        # ROOT-CAUSE FIX for the black strip on the right:
        # `place(relwidth=1, relheight=1)` makes the *canvas widget* track
        # the frame's real size, but the gradient/vignette image baked
        # below is only ever built at the (w, h) estimated from the
        # master window a moment earlier. Because of CTk's DPI/window
        # scaling and window-manager timing, that estimate can be a few
        # pixels narrower than what the canvas is actually placed at, so
        # a sliver on the right/bottom falls back to the canvas's own flat
        # `bg=_DEEP_NAVY` fill instead of the gradient - the visible "black"
        # strip (it doesn't blend in because the gradient is royal-blue at
        # the top, not navy).
        #
        # Fix: re-measure the canvas itself right after placing it - its
        # winfo_width()/winfo_height() is the one authoritative, already-
        # rendered size - and correct (w, h) to match *before* baking the
        # background, so the image always exactly covers the real canvas,
        # never smaller than it.
        self.canvas.update_idletasks()
        real_w, real_h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if real_w > 10 and real_h > 10:
            w, h = real_w, real_h
        self._bg_w, self._bg_h = w, h

        # Keep future live resizes authoritative too: react to the canvas's
        # own <Configure> (its true rendered size) rather than the parent
        # frame's, so the same class of off-by-a-few-px mismatch can never
        # reopen the gap after a window resize/maximize.
        self.canvas.bind("<Configure>", self._on_configure)

        # ---- 1) Background: gradient + baked-in vignette --------------
        # Built at the real (w, h) measured above, so it always covers
        # the full window - no cropping and no stretching needed.
        bg = _vertical_gradient_rgba(w, h, _ROYAL_BLUE, _DEEP_NAVY)
        bg = Image.alpha_composite(bg, _vignette(w, h, strength=120))
        self._bg_photo = ImageTk.PhotoImage(bg)
        self.canvas.create_image(0, 0, anchor="nw", image=self._bg_photo)

        cx = w / 2
        logo_cy = h * 0.33
        self._logo_cy = logo_cy

        # ---- 2) Floating particles (drawn early -> sit behind content) -
        self._particle_photo = ImageTk.PhotoImage(_soft_dot(7, _WHITE, 150))
        self._particles = []
        for _ in range(22):
            x = random.uniform(0, w)
            y = random.uniform(0, h)
            item = self.canvas.create_image(x, y, image=self._particle_photo)
            self._particles.append({
                "id": item, "x": x, "y": y,
                "vy": random.uniform(0.18, 0.45),
                "amp": random.uniform(4, 14),
                "phase": random.uniform(0, math.tau),
                "t": 0.0,
            })

        # ---- 3) Radial glow behind the logo (pulsing) ------------------
        self._glow_frames = []
        for k in range(8):
            alpha = int(95 + 45 * math.sin(k / 8 * math.tau))
            frame = ImageTk.PhotoImage(_radial_glow(360, _CYAN, max(30, alpha)))
            self._glow_frames.append(frame)
        self._glow_item = self.canvas.create_image(cx, logo_cy, image=self._glow_frames[0])
        self._glow_idx = 0

        # ---- 4) Logo: glassmorphism circle + icon (fade + scale in) ---
        self._logo_final_d = 112
        self._logo_frames = []
        steps = 11
        for i in range(steps + 1):
            t = i / steps
            eased = 1 - (1 - t) ** 3  # ease-out cubic, "premium" settle
            d = max(10, int(self._logo_final_d * (0.55 + 0.45 * eased)))
            frame = ImageTk.PhotoImage(_glass_circle(d, alpha_frac=eased))
            self._logo_frames.append(frame)
        self._logo_item = self.canvas.create_image(cx, logo_cy, image=self._logo_frames[0])
        self._icon_item = self.canvas.create_text(
            cx, logo_cy, text=styles.icon("shield"), font=self.f_icon, fill=_hex(_WHITE),
        )
        self.canvas.itemconfigure(self._icon_item, state="hidden")

        # ---- 5) App name - bold, letter-spaced -------------------------
        title_y = logo_cy + 95
        self._title_ids = self._draw_tracked_text(
            cx, title_y, config.APP_NAME, self.f_title, _hex(_gradient_color(title_y / h)),
            spacing=1,
        )
        self._title_target = _WHITE

        # ---- 6) Subtitle -------------------------------------------------
        subtitle_y = title_y + 32
        self._subtitle_id = self.canvas.create_text(
            cx, subtitle_y, text=config.APP_TAGLINE, font=self.f_subtitle,
            fill=_hex(_gradient_color(subtitle_y / h)), anchor="center",
        )
        self._subtitle_target = _SOFT_GRAY

        # ---- 7) Loading bar: rounded, blue -> cyan, glowing ------------
        bar_w, bar_h = 300, 8
        bar_y = subtitle_y + 52
        track_img = _rounded_rgba(bar_w, bar_h, bar_h // 2, (255, 255, 255, 26))
        self._track_photo = ImageTk.PhotoImage(track_img)
        self.canvas.create_image(cx, bar_y, image=self._track_photo)

        runner_w = int(bar_w * 0.36)
        runner_core = _rounded_gradient(runner_w, bar_h, bar_h // 2, _BLUE, _CYAN)
        runner_glow = _glow_pad(runner_core, pad=10, color=_CYAN, blur=6, alpha=140)
        self._runner_photo = ImageTk.PhotoImage(runner_glow)
        self._runner_w = runner_w
        self._track_x0 = cx - bar_w / 2
        self._track_w = bar_w
        self._track_y = bar_y
        self._runner_x = self._track_x0
        self._runner_dir = 1
        self._runner_item = self.canvas.create_image(
            self._runner_x + runner_w / 2, bar_y, image=self._runner_photo,
        )

        # ---- 8) Loading text (animated dots) ----------------------------
        loading_y = bar_y + 30
        self._loading_base = "Loading your smart civic experience"
        self._dot_idx = 0
        self._loading_id = self.canvas.create_text(
            cx, loading_y, text=self._loading_base + DOTS[0], font=self.f_loading,
            fill=_hex(_gradient_color(loading_y / h)), anchor="center",
        )
        self._loading_target = _FAINT_GRAY

        # ---- 9) Version - bottom center, tiny, light gray ---------------
        version_y = h - 92
        self._version_id = self.canvas.create_text(
            cx, version_y, text=f"Version {config.APP_VERSION}", font=self.f_version,
            fill=_hex(_gradient_color(version_y / h)), anchor="center",
        )
        self._version_target = (120, 126, 158)

        # ---- 10) Footer - bottom, fades in last --------------------------
        footer_y1, footer_y2 = h - 56, h - 36
        self._footer_id1 = self.canvas.create_text(
            cx, footer_y1, text="Powered by AI", font=self.f_footer,
            fill=_hex(_gradient_color(footer_y1 / h)), anchor="center",
        )
        self._footer_id2 = self.canvas.create_text(
            cx, footer_y2, text="Made for Smart Citizens", font=self.f_footer,
            fill=_hex(_gradient_color(footer_y2 / h)), anchor="center",
        )
        self._footer_target = (150, 156, 190)

    def _draw_tracked_text(self, cx, cy, text, font, fill, spacing=1):
        """Draw text with a small, precise letter-spacing (in px) by
        placing each character individually - real tracking, not a font
        trick."""
        tkf = tkfont.Font(family=font[0], size=font[1],
                           weight=font[2] if len(font) > 2 else "normal")
        widths = [tkf.measure(ch) for ch in text]
        total = sum(widths) + spacing * (len(text) - 1)
        x = cx - total / 2
        ids = []
        for ch, wd in zip(text, widths):
            item = self.canvas.create_text(x + wd / 2, cy, text=ch, font=font,
                                            fill=fill, anchor="center")
            ids.append(item)
            x += wd + spacing
        return ids

    # ------------------------------------------------------------------
    # ANIMATIONS (all purely decorative; each guards on self._alive())
    # ------------------------------------------------------------------
    def _start_particles(self):
        def tick():
            if not self._alive():
                return
            for p in self._particles:
                p["y"] -= p["vy"]
                p["t"] += 0.04
                sway = math.sin(p["t"] + p["phase"]) * p["amp"] * 0.05
                if p["y"] < -12:
                    p["y"] = self._bg_h + 12
                    p["x"] = random.uniform(0, self._bg_w)
                p["x"] += sway
                self.canvas.coords(p["id"], p["x"], p["y"])
            self._track(self.after(45, tick))
        tick()

    def _start_glow_pulse(self):
        def tick():
            if not self._alive():
                return
            self._glow_idx = (self._glow_idx + 1) % len(self._glow_frames)
            self.canvas.itemconfigure(self._glow_item, image=self._glow_frames[self._glow_idx])
            self._track(self.after(160, tick))
        self._track(self.after(160, tick))

    def _start_logo_intro(self):
        def step(i):
            if not self._alive():
                return
            self.canvas.itemconfigure(self._logo_item, image=self._logo_frames[i])
            if i >= len(self._logo_frames) - 3:
                self.canvas.itemconfigure(self._icon_item, state="normal")
            if i < len(self._logo_frames) - 1:
                self._track(self.after(28, lambda: step(i + 1)))
        step(0)

    def _start_progress_sweep(self):
        def tick():
            if not self._alive():
                return
            self._runner_x += self._runner_dir * 6
            left = self._track_x0
            right = self._track_x0 + self._track_w - self._runner_w
            if self._runner_x >= right:
                self._runner_x = right
                self._runner_dir = -1
            elif self._runner_x <= left:
                self._runner_x = left
                self._runner_dir = 1
            self.canvas.coords(self._runner_item,
                                self._runner_x + self._runner_w / 2, self._track_y)
            self._track(self.after(16, tick))
        tick()

    def _start_dots_loop(self):
        def tick():
            if not self._alive():
                return
            self._dot_idx = (self._dot_idx + 1) % len(DOTS)
            self.canvas.itemconfigure(self._loading_id,
                                       text=self._loading_base + DOTS[self._dot_idx])
            self._track(self.after(450, tick))
        self._track(self.after(450, tick))

    def _fade_items(self, item_ids, start_rgb, target_rgb, steps=14, interval=30, delay=0):
        if isinstance(item_ids, int):
            item_ids = [item_ids]

        def step(i):
            if not self._alive():
                return
            t = i / steps
            color = _hex(_lerp_color(start_rgb, target_rgb, t))
            for iid in item_ids:
                self.canvas.itemconfigure(iid, fill=color)
            if i < steps:
                self._track(self.after(interval, lambda: step(i + 1)))
        self._track(self.after(delay, lambda: step(0)))

    def _start_text_fades(self):
        # Fade Up feel: title / subtitle / loading text settle in with a
        # staggered fade shortly after the logo starts appearing.
        self._fade_items(self._title_ids, _gradient_color(self._logo_cy / self._bg_h),
                          self._title_target, delay=180)
        self._fade_items(self._subtitle_id, _gradient_color(0.5), self._subtitle_target, delay=320)
        self._fade_items(self._loading_id, _gradient_color(0.6), self._loading_target, delay=460)
        self._fade_items(self._version_id, _gradient_color(0.85), self._version_target, delay=600)
        self._fade_items([self._footer_id1, self._footer_id2],
                          _gradient_color(0.92), self._footer_target, delay=750, steps=16)

    # ------------------------------------------------------------------
    # RESPONSIVE BACKDROP - keeps the splash covering 100% of the window
    # (no blank gaps) at any resolution, including live resizes/maximize.
    # Purely a coverage/centering fix: colors, shapes, motion and timing
    # are all identical to the non-resized case, and the logo is always
    # redrawn at its fixed diameter (never stretched/distorted).
    # ------------------------------------------------------------------
    def _on_configure(self, event):
        if event.widget is not self.canvas or not self._alive():
            return
        w, h = event.width, event.height
        if w < 50 or h < 50:
            return
        if (w, h) == (self._bg_w, self._bg_h):
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        # Debounce so a drag-resize doesn't rebuild on every pixel.
        self._resize_job = self.after(120, lambda: self._rebuild(w, h))

    def _rebuild(self, w, h):
        self._resize_job = None
        if not self._alive():
            return

        # Stop only the decorative animation timers (particles, glow,
        # progress bar, dots, fades, logo intro) - the 10s auto-advance
        # timer is tracked separately and is left completely untouched.
        for after_id in self._after_ids:
            try:
                self.after_cancel(after_id)
            except Exception:
                pass
        self._after_ids = []
        self._photo_refs = []

        self.canvas.destroy()
        self._build_ui(w, h)

        self._start_particles()
        self._start_logo_intro()
        self._start_glow_pulse()
        self._start_progress_sweep()
        self._start_dots_loop()
        self._start_text_fades()

    # ------------------------------------------------------------------
    # FINISH
    # ------------------------------------------------------------------
    def _cancel_all(self):
        self._closing = True
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        for after_id in self._after_ids:
            try:
                self.after_cancel(after_id)
            except Exception:
                pass
        self._after_ids = []
        try:
            self.after_cancel(self._finish_after_id)
        except Exception:
            pass

    def _finish(self):
        self._cancel_all()
        self.on_finish()
