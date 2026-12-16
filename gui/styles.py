"""
styles.py
---------
CIVIC AI - Premium Design System
=================================
This module is the single source of truth for the app's visual identity:
colors, typography, spacing, and a library of reusable premium widgets
(cards with soft shadows, gradient banners, pill badges, modern buttons,
toast notifications, sidebar nav items, icon bullets, animated counters).

IMPORTANT: This file is UI/UX ONLY. It contains no business logic,
database access, or AI logic - it only builds and styles widgets.
Every screen in gui/ imports from here to stay visually consistent.
"""

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFilter
import config

# ============================================================================
# TYPOGRAPHY
# ============================================================================
# "Segoe UI" is used as the base family because it renders natively and
# crisply on every Windows desktop (the target platform for this CTk app).
# If Inter / Poppins are installed on the machine, swap FONT_FAMILY below.
FONT_FAMILY = "Segoe UI"

FONT_DISPLAY = (FONT_FAMILY, 32, "bold")     # Hero / splash titles
FONT_TITLE = (FONT_FAMILY, 24, "bold")       # Page / card titles
FONT_HEADING = (FONT_FAMILY, 17, "bold")     # Section headings
FONT_SUBTITLE = (FONT_FAMILY, 14)            # Supporting subtitle text
FONT_BODY = (FONT_FAMILY, 13)                # Body copy
FONT_BODY_BOLD = (FONT_FAMILY, 13, "bold")
FONT_SMALL = (FONT_FAMILY, 11)               # Captions / meta text
FONT_BUTTON = (FONT_FAMILY, 13, "bold")
FONT_BUTTON_LG = (FONT_FAMILY, 15, "bold")
FONT_BRAND = (FONT_FAMILY, 19, "bold")       # App wordmark in headers/sidebar

# ============================================================================
# SPACING / RADIUS
# ============================================================================
SPACE_XS, SPACE_SM, SPACE_MD, SPACE_LG, SPACE_XL = 4, 8, 16, 24, 32
RADIUS_SM, RADIUS_MD, RADIUS_LG, RADIUS_XL = 8, 12, 16, 22

# Simple icon glyph set (no external asset files needed - renders on every
# machine via the system emoji/symbol font, keeps a consistent modern style).
ICONS = {
    "home": "\U0001F3E0", "chat": "\U0001F4AC", "complaint": "\U0001F4CB",
    "add": "\u2795", "user": "\U0001F464", "bell": "\U0001F514",
    "search": "\U0001F50D", "location": "\U0001F4CD", "calendar": "\U0001F4C5",
    "clock": "\U0001F550", "shield": "\U0001F6E1\uFE0F", "alert": "\u26A0\uFE0F",
    "scheme": "\U0001F3DB\uFE0F", "phone": "\U0001F4DE", "office": "\U0001F3E2",
    "logout": "\u23FB", "settings": "\u2699\uFE0F", "check": "\u2705",
    "cross": "\u274C", "eye": "\U0001F441\uFE0F", "eye_off": "\U0001F576\uFE0F",
    "send": "\u27A4", "sparkle": "\u2728", "chart": "\U0001F4CA",
    "camera": "\U0001F4F7", "video": "\U0001F3A5", "doc": "\U0001F4C4",
    "mic": "\U0001F3A4", "star": "\u2B50", "arrow_right": "\u2192",
    "back": "\u2190", "menu": "\u2630", "dashboard": "\U0001F4CA",
    "officer": "\U0001F46E", "admin": "\U0001F6E0\uFE0F",
}


def icon(name: str) -> str:
    return ICONS.get(name, "\u2022")


# ============================================================================
# INTERNAL: rounded-rect image generation (Pillow) for soft shadows / gradients
# ============================================================================
_image_cache = {}


def _cache_or_build(key, builder):
    if key not in _image_cache:
        _image_cache[key] = builder()
    return _image_cache[key]


def gradient_image(width, height, color_start, color_end, direction="horizontal", radius=0):
    """Build a CTkImage with a smooth linear gradient, optionally rounded."""
    key = ("grad", width, height, color_start, color_end, direction, radius)

    def build():
        w, h = max(width, 1), max(height, 1)
        base = Image.new("RGB", (w, h), color_start)
        top = Image.new("RGB", (w, h), color_end)
        mask = Image.new("L", (w, h))
        span = (w if direction == "horizontal" else h) - 1
        span = max(span, 1)
        for i in range(w if direction == "horizontal" else h):
            value = int(255 * (i / span))
            if direction == "horizontal":
                for y in range(h):
                    mask.putpixel((i, y), value)
            else:
                for x in range(w):
                    mask.putpixel((x, i), value)
        grad = Image.composite(top, base, mask).convert("RGBA")
        if radius:
            m = Image.new("L", (w, h), 0)
            ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
            grad.putalpha(m)
        return ctk.CTkImage(light_image=grad, dark_image=grad, size=(w, h))

    return _cache_or_build(key, build)


def shadow_image(width, height, radius=18, blur=14, opacity=55):
    """Soft drop-shadow behind a card: a blurred rounded rectangle."""
    key = ("shadow", width, height, radius, blur, opacity)

    def build():
        pad = blur * 2
        w, h = width + pad, height + pad
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle(
            (pad // 2, pad // 2, w - pad // 2, h - pad // 2),
            radius=radius, fill=(30, 32, 60, opacity),
        )
        img = img.filter(ImageFilter.GaussianBlur(blur / 2))
        return ctk.CTkImage(light_image=img, dark_image=img, size=(w, h))

    return _cache_or_build(key, build)


# ============================================================================
# CARDS
# ============================================================================
def make_card(parent, elevated=True, radius=RADIUS_LG, **kwargs):
    """A premium rounded card. Drop-in replacement for the old make_card()."""
    defaults = dict(
        fg_color=config.CARD_BG, corner_radius=radius,
        border_width=1, border_color=config.BORDER_COLOR,
    )
    defaults.update(kwargs)
    card = ctk.CTkFrame(parent, **defaults)
    return card


def floating_card(parent, width, height, radius=RADIUS_XL):
    """A card with a real soft drop-shadow behind it (Pillow-rendered).

    Returns (wrapper, card): place/pack the *wrapper*, then put your
    content inside *card*. The shadow is purely decorative and sits
    behind the card automatically.
    """
    wrapper = ctk.CTkFrame(parent, fg_color="transparent", width=width, height=height)
    wrapper.pack_propagate(False)
    shadow = ctk.CTkLabel(wrapper, text="", image=shadow_image(width, height, radius))
    shadow.place(relx=0.5, rely=0.52, anchor="center")
    card = ctk.CTkFrame(wrapper, width=width, height=height, corner_radius=radius,
                         fg_color=config.CARD_BG, border_width=1, border_color=config.BORDER_COLOR)
    card.place(relx=0.5, rely=0.5, anchor="center")
    card.pack_propagate(False)
    return wrapper, card


def gradient_banner(parent, width, height, radius=RADIUS_XL,
                     color_start=None, color_end=None, direction="horizontal"):
    """A rounded gradient panel (hero sections, headers, sidebars)."""
    color_start = color_start or config.PRIMARY_COLOR
    color_end = color_end or config.ACCENT_PURPLE
    img = gradient_image(width, height, color_start, color_end, direction, radius)
    panel = ctk.CTkLabel(parent, text="", image=img, width=width, height=height)
    return panel


# ============================================================================
# BUTTONS
# ============================================================================
def primary_button(parent, text, command=None, width=220, height=44,
                    icon_text=None, large=False, **kwargs):
    label = f"{icon_text}  {text}" if icon_text else text
    defaults = dict(
        text=label, command=command, width=width, height=height,
        corner_radius=height // 2, font=FONT_BUTTON_LG if large else FONT_BUTTON,
        fg_color=config.PRIMARY_COLOR, hover_color=config.PRIMARY_DARK,
        text_color="white",
    )
    defaults.update(kwargs)
    return ctk.CTkButton(parent, **defaults)


def secondary_button(parent, text, command=None, width=220, height=44,
                      icon_text=None, **kwargs):
    label = f"{icon_text}  {text}" if icon_text else text
    defaults = dict(
        text=label, command=command, width=width, height=height,
        corner_radius=height // 2, font=FONT_BUTTON,
        fg_color=config.SECONDARY_COLOR, hover_color=config.SECONDARY_DARK,
        text_color="white",
    )
    defaults.update(kwargs)
    return ctk.CTkButton(parent, **defaults)


def ghost_button(parent, text, command=None, width=180, height=40,
                  icon_text=None, color=None, **kwargs):
    label = f"{icon_text}  {text}" if icon_text else text
    color = color or config.PRIMARY_COLOR
    defaults = dict(
        text=label, command=command, width=width, height=height,
        corner_radius=height // 2, font=FONT_BUTTON,
        fg_color="transparent", hover_color=config.PRIMARY_LIGHT,
        text_color=color, border_width=1, border_color=config.BORDER_COLOR,
    )
    defaults.update(kwargs)
    return ctk.CTkButton(parent, **defaults)


def danger_button(parent, text, command=None, width=180, height=40, **kwargs):
    defaults = dict(
        text=text, command=command, width=width, height=height,
        corner_radius=height // 2, font=FONT_BUTTON,
        fg_color=config.DANGER_COLOR, hover_color="#B91C1C", text_color="white",
    )
    defaults.update(kwargs)
    return ctk.CTkButton(parent, **defaults)


def icon_pill_button(parent, icon_text, command=None, size=40, bg="transparent",
                      fg=None, hover=None, **kwargs):
    """Small round icon-only button, used in top bars (bell, profile, etc.)."""
    defaults = dict(
        text=icon_text, command=command, width=size, height=size,
        corner_radius=size // 2, font=(FONT_FAMILY, 15),
        fg_color=bg, hover_color=hover or config.PRIMARY_LIGHT,
        text_color=fg or config.TEXT_DARK,
    )
    defaults.update(kwargs)
    return ctk.CTkButton(parent, **defaults)


# ============================================================================
# INPUTS
# ============================================================================
def modern_entry(parent, placeholder="", width=320, height=44, show=None, **kwargs):
    defaults = dict(
        placeholder_text=placeholder, width=width, height=height, show=show or "",
        corner_radius=RADIUS_MD, border_width=1, border_color=config.BORDER_COLOR,
        fg_color=config.CARD_ALT_BG, font=FONT_BODY,
        placeholder_text_color=config.TEXT_FAINT,
    )
    defaults.update(kwargs)
    return ctk.CTkEntry(parent, **defaults)


def password_field(parent, placeholder="Password", width=320, height=44):
    """Returns (container_frame, entry). A show/hide eye toggle is built in."""
    container = ctk.CTkFrame(parent, fg_color="transparent", width=width, height=height)
    entry = modern_entry(container, placeholder=placeholder, width=width, height=height, show="*")
    entry.place(x=0, y=0)

    state = {"visible": False}

    def _toggle():
        state["visible"] = not state["visible"]
        entry.configure(show="" if state["visible"] else "*")
        toggle_btn.configure(text=icon("eye_off") if state["visible"] else icon("eye"))

    toggle_btn = ctk.CTkButton(
        container, text=icon("eye"), width=30, height=30, corner_radius=15,
        fg_color="transparent", hover_color=config.PRIMARY_LIGHT,
        text_color=config.TEXT_MUTED, font=(FONT_FAMILY, 12), command=_toggle,
    )
    toggle_btn.place(x=width - 38, y=(height - 30) // 2)
    container.pack_propagate(False)
    return container, entry


# ============================================================================
# BADGES
# ============================================================================
def badge(parent, text, bg, fg="white", **kwargs):
    defaults = dict(
        text=f"  {text}  ", font=(FONT_FAMILY, 11, "bold"),
        fg_color=bg, text_color=fg, corner_radius=999,
    )
    defaults.update(kwargs)
    return ctk.CTkLabel(parent, **defaults)


def status_badge_color(status: str) -> str:
    mapping = {
        "Received": "#F59E0B",
        "Verified": "#0EA5E9",
        "Assigned": "#7C3AED",
        "In Progress": "#F97316",
        "Completed": "#16A34A",
        "Rejected": "#DC2626",
    }
    return mapping.get(status, "#6B7280")


def severity_badge_color(level: str) -> str:
    mapping = {"Low": "#16A34A", "Medium": "#F59E0B", "High": "#F97316", "Critical": "#DC2626"}
    return mapping.get(level, "#6B7280")


def status_badge(parent, status, **kwargs):
    return badge(parent, status, bg=status_badge_color(status), **kwargs)


def severity_badge(parent, level, **kwargs):
    return badge(parent, level, bg=severity_badge_color(level), **kwargs)


# ============================================================================
# NAVIGATION (sidebar item, used by dashboards)
# ============================================================================
def sidebar_nav_button(parent, text, icon_text, command=None, active=False, width=210, height=46):
    fg = config.SIDEBAR_ACTIVE if active else "transparent"
    text_color = "white" if active else "#C7C9E0"
    btn = ctk.CTkButton(
        parent, text=f"  {icon_text}   {text}", anchor="w", command=command,
        width=width, height=height, corner_radius=RADIUS_MD,
        fg_color=fg, hover_color=config.SIDEBAR_HOVER,
        text_color=text_color, font=FONT_BODY_BOLD if active else FONT_BODY,
    )
    return btn


# ============================================================================
# SECTION LABELS / MISC
# ============================================================================
def section_label(parent, text, **kwargs):
    return ctk.CTkLabel(parent, text=text, font=FONT_HEADING, anchor="w",
                         text_color=config.TEXT_DARK, **kwargs)


def muted_label(parent, text, **kwargs):
    return ctk.CTkLabel(parent, text=text, font=FONT_BODY, anchor="w",
                         text_color=config.TEXT_MUTED, **kwargs)


def divider(parent, **kwargs):
    defaults = dict(fg_color=config.BORDER_COLOR, height=1)
    defaults.update(kwargs)
    return ctk.CTkFrame(parent, **defaults)


def stat_card(parent, label, value, icon_text="\u2B50", accent=None, width=200, height=100):
    """Small KPI card used on dashboards, e.g. 'Total Complaints  128'."""
    accent = accent or config.PRIMARY_COLOR
    card = make_card(parent, width=width, height=height)
    card.pack_propagate(False)
    top = ctk.CTkFrame(card, fg_color="transparent")
    top.pack(fill="x", padx=16, pady=(14, 0))
    ctk.CTkLabel(top, text=icon_text, font=(FONT_FAMILY, 18),
                 text_color=accent).pack(side="left")
    ctk.CTkLabel(card, text=str(value), font=(FONT_FAMILY, 26, "bold"),
                 text_color=config.TEXT_DARK, anchor="w").pack(anchor="w", padx=16, pady=(2, 0))
    ctk.CTkLabel(card, text=label, font=FONT_SMALL, text_color=config.TEXT_MUTED,
                 anchor="w").pack(anchor="w", padx=16, pady=(0, 12))
    return card


# ============================================================================
# TOAST NOTIFICATIONS (replaces tkinter.messagebox popups where appropriate)
# ============================================================================
class Toast(ctk.CTkToplevel):
    """A modern, auto-dismissing toast notification (bottom-right corner)."""

    _TYPE_STYLE = {
        "success": (config.SECONDARY_COLOR, "\u2705"),
        "error": (config.DANGER_COLOR, "\u274C"),
        "warning": (config.WARNING_COLOR, "\u26A0\uFE0F"),
        "info": (config.PRIMARY_COLOR, "\u2139\uFE0F"),
    }

    def __init__(self, master, message, kind="info", title=None, duration=2600):
        super().__init__(master)
        color, glyph = self._TYPE_STYLE.get(kind, self._TYPE_STYLE["info"])
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass
        self.configure(fg_color="transparent")

        card = ctk.CTkFrame(self, corner_radius=RADIUS_MD, fg_color=config.CARD_BG,
                             border_width=1, border_color=config.BORDER_COLOR)
        card.pack(fill="both", expand=True)
        strip = ctk.CTkFrame(card, width=5, fg_color=color, corner_radius=0)
        strip.pack(side="left", fill="y")
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(side="left", fill="both", expand=True, padx=(12, 18), pady=12)
        if title:
            ctk.CTkLabel(body, text=f"{glyph}  {title}", font=FONT_BODY_BOLD,
                         text_color=config.TEXT_DARK, anchor="w").pack(anchor="w")
        ctk.CTkLabel(body, text=message, font=FONT_SMALL, text_color=config.TEXT_MUTED,
                     anchor="w", justify="left", wraplength=260).pack(anchor="w", pady=(2, 0))

        self.update_idletasks()
        w, h = 320, max(self.winfo_reqheight(), 70)
        master_x = master.winfo_rootx() + master.winfo_width() - w - 24
        master_y = master.winfo_rooty() + master.winfo_height() - h - 24
        self.geometry(f"{w}x{h}+{master_x}+{master_y}")
        self._fade_in()
        self.after(duration, self._fade_out)

    def _fade_in(self, alpha=0.0):
        try:
            alpha = min(alpha + 0.15, 1.0)
            self.attributes("-alpha", alpha)
            if alpha < 1.0:
                self.after(15, lambda: self._fade_in(alpha))
        except Exception:
            pass

    def _fade_out(self, alpha=1.0):
        try:
            alpha = max(alpha - 0.12, 0.0)
            self.attributes("-alpha", alpha)
            if alpha > 0.0:
                self.after(15, lambda: self._fade_out(alpha))
            else:
                self.destroy()
        except Exception:
            self.destroy()


def show_toast(master, message, kind="info", title=None, duration=2600):
    """Convenience wrapper - fire-and-forget toast."""
    try:
        return Toast(master, message, kind=kind, title=title, duration=duration)
    except Exception:
        # Toplevel/alpha isn't supported on every platform - fail silently
        # rather than ever interrupting the user's flow.
        return None
