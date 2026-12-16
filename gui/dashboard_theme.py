"""
dashboard_theme.py
-------------------
Premium "Dark Blue Glassmorphism" design system used ONLY by the
Citizen Dashboard (gui/citizen_dashboard.py).

Nothing here is imported by, or affects, any other screen (login,
registration, home, admin dashboard, officer dashboard). The global
`config.py` palette used by every other screen is untouched - this
module defines its own independent set of colors/fonts/helpers so the
Citizen Dashboard can get a full premium redesign without changing the
look of anything else in the app.

Style reference: Microsoft Fluent Design / Windows 11 / Adobe Creative
Cloud - dark, glassy cards, soft blue glow, rounded corners, crisp
typography.
"""

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFilter

# ============================================================================
# COLOR PALETTE
# ============================================================================
BG = "#07142A"              # App background
CARD = "#152238"            # Glass card surface
CARD_ALT = "#0F1C33"        # Slightly deeper card (nested panels)
CARD_HOVER = "#1B2C4A"      # Hover state for interactive cards

PRIMARY = "#2563EB"
PRIMARY_DARK = "#1D4ED8"
PRIMARY_SOFT = "#1E3A6E"
ACCENT = "#38BDF8"          # Sky-blue glow accent
ACCENT_SOFT = "#123249"

SUCCESS = "#22C55E"
WARNING = "#FBBF24"
DANGER = "#F87171"
INFO = "#38BDF8"

TEXT = "#EAF2FF"
TEXT_MUTED = "#8FA6C4"
TEXT_FAINT = "#5E7599"

BORDER = "#223A5E"          # Subtle glass edge
BORDER_STRONG = "#2E4A73"
GLOW_BORDER = ACCENT        # Border color used on hover / focus

RADIUS = 20
RADIUS_SM = 14
RADIUS_PILL = 999

# ============================================================================
# THEME MODE (Light / Dark / System)
# ----------------------------------------------------------------------------
# This module is the single source of truth for color used by the Citizen,
# Admin and Officer dashboards, so switching "Theme Mode" here switches the
# whole dashboard experience. Only the surface/text/border family of colors
# is swapped - brand color (PRIMARY/ACCENT) and semantic status colors
# (SUCCESS/WARNING/DANGER/INFO) are kept identical in both modes so this is
# a pure recolor of the existing design, never a redesign.
#
# set_mode() overwrites this module's own globals in place, so every helper
# below (card(), ghost_button(), section_title(), etc.) - and every screen
# built afterwards via `dt.BG` / `dt.CARD` / ... - automatically reflects
# the new palette the next time it renders. Nothing about layout, spacing,
# radii or typography changes.
# ============================================================================
_DARK_PALETTE = dict(
    BG=BG, CARD=CARD, CARD_ALT=CARD_ALT, CARD_HOVER=CARD_HOVER,
    TEXT=TEXT, TEXT_MUTED=TEXT_MUTED, TEXT_FAINT=TEXT_FAINT,
    BORDER=BORDER, BORDER_STRONG=BORDER_STRONG,
)

_LIGHT_PALETTE = dict(
    BG="#F4F7FC", CARD="#FFFFFF", CARD_ALT="#F1F5FA", CARD_HOVER="#E7EEF9",
    TEXT="#0F172A", TEXT_MUTED="#475569", TEXT_FAINT="#94A3B8",
    BORDER="#E2E8F0", BORDER_STRONG="#CBD5E1",
)

CURRENT_MODE = "dark"  # matches the original/default palette above


def get_mode() -> str:
    """Currently active palette - 'light' or 'dark' (never 'system' - callers
    resolve 'system' to an effective light/dark value before calling set_mode)."""
    return CURRENT_MODE


def set_mode(mode: str):
    """
    Switch the shared dashboard color palette. `mode` must be 'light' or
    'dark' - resolve 'System Default' to one of these before calling.
    Existing already-rendered widgets are unaffected until the screen is
    rebuilt (see CivicAIApp.refresh_theme in main.py); any widget created
    after this call picks up the new colors automatically.
    """
    global CURRENT_MODE
    palette = _LIGHT_PALETTE if mode == "light" else _DARK_PALETTE
    globals().update(palette)
    globals()["GLOW_BORDER"] = ACCENT
    CURRENT_MODE = "light" if mode == "light" else "dark"

# ============================================================================
# TYPOGRAPHY
# ============================================================================
FONT_FAMILY = "Segoe UI"

FONT_DISPLAY = (FONT_FAMILY, 26, "bold")
FONT_H1 = (FONT_FAMILY, 20, "bold")
FONT_H2 = (FONT_FAMILY, 16, "bold")
FONT_STAT = (FONT_FAMILY, 30, "bold")
FONT_BODY = (FONT_FAMILY, 13)
FONT_BODY_BOLD = (FONT_FAMILY, 13, "bold")
FONT_SMALL = (FONT_FAMILY, 11)
FONT_SMALL_BOLD = (FONT_FAMILY, 11, "bold")
FONT_BUTTON = (FONT_FAMILY, 13, "bold")
FONT_ICON_LG = (FONT_FAMILY, 26)
FONT_ICON_XL = (FONT_FAMILY, 34)


# ============================================================================
# CARD / SURFACE HELPERS
# ============================================================================
def card(parent, radius=RADIUS, fg_color=None, border_color=None, border_width=1, **kwargs):
    """A flat glass-style card (no image compositing - cheap & fast)."""
    if fg_color is None:
        fg_color = CARD
    if border_color is None:
        border_color = BORDER
    defaults = dict(fg_color=fg_color, corner_radius=radius,
                     border_width=border_width, border_color=border_color)
    defaults.update(kwargs)
    return ctk.CTkFrame(parent, **defaults)


_shadow_cache = {}


def shadow_image(width, height, radius=24, blur=18, opacity=90,
                  color=(3, 10, 25)):
    """Soft drop shadow used behind the hero/welcome card for extra depth."""
    key = (width, height, radius, blur, opacity, color)
    if key in _shadow_cache:
        return _shadow_cache[key]
    pad = blur * 2
    w, h = max(width + pad, 1), max(height + pad, 1)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((pad // 2, pad // 2, w - pad // 2, h - pad // 2),
                            radius=radius, fill=(*color, opacity))
    img = img.filter(ImageFilter.GaussianBlur(blur / 2))
    image = ctk.CTkImage(light_image=img, dark_image=img, size=(w, h))
    _shadow_cache[key] = image
    return image


def glow_card(parent, width, height, radius=RADIUS):
    """A card with a soft blue-glow drop shadow behind it. Returns
    (wrapper, card) - pack/grid the wrapper, put content in the card."""
    wrapper = ctk.CTkFrame(parent, fg_color="transparent")
    shadow_lbl = ctk.CTkLabel(wrapper, text="", image=shadow_image(width, height, radius))
    shadow_lbl.place(relx=0.5, rely=0.54, anchor="center")
    inner = card(wrapper, radius=radius, width=width, height=height)
    inner.place(relx=0.5, rely=0.5, anchor="center")
    inner.pack_propagate(False)
    return wrapper, inner


_avatar_cache = {}


def initials_avatar(initials, size=42, bg=PRIMARY, fg="white"):
    """Round avatar with initials - used in the header instead of a photo."""
    key = (initials, size, bg, fg)
    if key in _avatar_cache:
        return _avatar_cache[key]
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((0, 0, size - 1, size - 1), fill=bg)
    try:
        from PIL import ImageFont
        font = ImageFont.truetype("segoeui.ttf", int(size * 0.4))
    except Exception:
        font = None
    if font:
        bbox = draw.textbbox((0, 0), initials, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(((size - tw) / 2 - bbox[0], (size - th) / 2 - bbox[1]),
                   initials, font=font, fill=fg)
    else:
        draw.text((size * 0.28, size * 0.22), initials, fill=fg)
    image = ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))
    _avatar_cache[key] = image
    return image


# ============================================================================
# HOVER / GLOW INTERACTIONS
# ============================================================================
def bind_hover(widget, base_border=None, hover_border=None,
               base_fg=None, hover_fg=None):
    """Generic hover glow: lightens the border (and optionally the fill)
    of a CTkFrame/CTkButton on mouse enter, restores it on leave."""
    if base_border is None:
        base_border = BORDER
    if hover_border is None:
        hover_border = GLOW_BORDER

    def on_enter(_e=None):
        try:
            if hover_fg is not None:
                widget.configure(border_color=hover_border, fg_color=hover_fg)
            else:
                widget.configure(border_color=hover_border)
        except Exception:
            pass

    def on_leave(_e=None):
        try:
            if base_fg is not None:
                widget.configure(border_color=base_border, fg_color=base_fg)
            else:
                widget.configure(border_color=base_border)
        except Exception:
            pass

    widget.bind("<Enter>", on_enter)
    widget.bind("<Leave>", on_leave)
    return widget


def _lerp_hex(c1, c2, t):
    c1 = c1.lstrip("#")
    c2 = c2.lstrip("#")
    r1, g1, b1 = int(c1[0:2], 16), int(c1[2:4], 16), int(c1[4:6], 16)
    r2, g2, b2 = int(c2[0:2], 16), int(c2[2:4], 16), int(c2[4:6], 16)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def fade_in(widget, target_color=None, from_color=None, steps=10, delay=16):
    """Simulated fade-in: since plain CTkFrames have no real alpha
    channel, we approximate a 'materializing' effect by interpolating
    the frame's fill color from the page background up to its final
    card color over a few quick steps."""
    if target_color is None:
        target_color = CARD
    if from_color is None:
        from_color = BG

    def step(i=0):
        try:
            if not widget.winfo_exists():
                return
            t = min(i / steps, 1.0)
            widget.configure(fg_color=_lerp_hex(from_color, target_color, t))
            if i < steps:
                widget.after(delay, lambda: step(i + 1))
        except Exception:
            pass

    step(0)


def animate_count(label, target, duration_ms=700, suffix="", prefix=""):
    """Counts a CTkLabel's displayed number up from 0 to `target`."""
    target = int(target)
    steps = max(min(target, 24), 8) if target > 0 else 1
    step_delay = max(duration_ms // steps, 12)

    def step(i=0):
        try:
            if not label.winfo_exists():
                return
            value = round(target * (i / steps))
            label.configure(text=f"{prefix}{value}{suffix}")
            if i < steps:
                label.after(step_delay, lambda: step(i + 1))
            else:
                label.configure(text=f"{prefix}{target}{suffix}")
        except Exception:
            pass

    step(0)


def animate_progress(bar, target_fraction, duration_ms=800):
    """Animates a CTkProgressBar from 0 to `target_fraction` (0.0-1.0)."""
    target_fraction = max(0.0, min(1.0, target_fraction))
    steps = 20
    step_delay = max(duration_ms // steps, 10)

    def step(i=0):
        try:
            if not bar.winfo_exists():
                return
            bar.set(target_fraction * (i / steps))
            if i < steps:
                bar.after(step_delay, lambda: step(i + 1))
        except Exception:
            pass

    step(0)


# ============================================================================
# SMALL REUSABLE WIDGETS
# ============================================================================
def section_title(parent, text, subtitle=None):
    wrap = ctk.CTkFrame(parent, fg_color="transparent")
    ctk.CTkLabel(wrap, text=text, font=FONT_H1, text_color=TEXT, anchor="w").pack(anchor="w")
    if subtitle:
        ctk.CTkLabel(wrap, text=subtitle, font=FONT_SMALL, text_color=TEXT_MUTED,
                     anchor="w").pack(anchor="w", pady=(2, 0))
    return wrap


def pill(parent, text, bg=PRIMARY, fg="white", font=FONT_SMALL_BOLD):
    return ctk.CTkLabel(parent, text=f"  {text}  ", font=font, fg_color=bg,
                         text_color=fg, corner_radius=RADIUS_PILL)


def status_color(status: str) -> str:
    mapping = {
        "Received": WARNING,
        "Verified": INFO,
        "Assigned": "#A78BFA",
        "In Progress": "#FB923C",
        "Completed": SUCCESS,
        "Rejected": DANGER,
    }
    return mapping.get(status, TEXT_MUTED)


def ghost_button(parent, text, command=None, width=140, height=38, icon_text=None, **kwargs):
    label = f"{icon_text}  {text}" if icon_text else text
    defaults = dict(
        text=label, command=command, width=width, height=height,
        corner_radius=RADIUS_SM, font=FONT_BUTTON, fg_color="transparent",
        hover_color=CARD_HOVER, text_color=ACCENT, border_width=1, border_color=BORDER_STRONG,
    )
    defaults.update(kwargs)
    return ctk.CTkButton(parent, **defaults)


def solid_button(parent, text, command=None, width=180, height=42, icon_text=None, **kwargs):
    label = f"{icon_text}  {text}" if icon_text else text
    defaults = dict(
        text=label, command=command, width=width, height=height,
        corner_radius=height // 2, font=FONT_BUTTON, fg_color=PRIMARY,
        hover_color=PRIMARY_DARK, text_color="white",
    )
    defaults.update(kwargs)
    return ctk.CTkButton(parent, **defaults)


# ============================================================================
# DROPDOWN / COMBOBOX POPUP COLORS
# ----------------------------------------------------------------------------
# CTkComboBox only resolves a color from THIS module's dark palette for the
# arguments a caller explicitly passes in. Any color argument that is left
# unset falls back to CustomTkinter's own theme JSON, which picks a
# light-mode or dark-mode value based on ctk.set_appearance_mode(...) - a
# GLOBAL setting that is independent of this app's custom dark palette.
#
# Every CTkComboBox in this app previously set `dropdown_fg_color` (dark)
# and `text_color` (light) explicitly, but left `dropdown_text_color` and
# `dropdown_hover_color` unset. Because the app's global appearance mode
# resolves to "light" (see config.APPEARANCE_MODE), CTk filled those two
# gaps in with its light-mode defaults - a near-black popup text color on
# top of the explicitly dark popup background above. Hovering an item
# swapped in CTk's (also unset -> light-mode) hover color, which happened
# to contrast enough to make the text momentarily readable. That is the
# exact "dark text on dark background, only visible on hover" bug.
#
# Fix: never let a dropdown color fall back to CTk's theme defaults. Every
# popup-related color is defined once here and always passed explicitly.
# ============================================================================
DROPDOWN_BG = "#1F2937"          # popup list background (dark gray)
DROPDOWN_HOVER = "#2563EB"       # popup item hover background (blue)
DROPDOWN_TEXT = "#FFFFFF"        # popup item text (white)
DROPDOWN_SELECTED_TEXT = "#FFFFFF"  # text color of the item under the cursor


def combo_box(parent, **kwargs):
    """
    Drop-in replacement for ctk.CTkComboBox. Guarantees the popup list is
    always readable in this app's dark UI, on the Citizen, Admin, and
    Officer dashboards - and on any future page - regardless of the
    global ctk.set_appearance_mode(...) value.

    Always import and use this instead of calling ctk.CTkComboBox(...)
    directly. Any keyword below can still be overridden per-call.
    """
    defaults = dict(
        fg_color=CARD_ALT,
        border_color=BORDER,
        button_color=PRIMARY,
        button_hover_color=PRIMARY_DARK,
        text_color=TEXT,
        font=FONT_BODY,
        dropdown_fg_color=DROPDOWN_BG,
        dropdown_hover_color=DROPDOWN_HOVER,
        dropdown_text_color=DROPDOWN_TEXT,
        dropdown_font=FONT_BODY,
    )
    defaults.update(kwargs)
    return ctk.CTkComboBox(parent, **defaults)


# ============================================================================
# DISASTER / EMERGENCY UI COMPONENTS
# ----------------------------------------------------------------------------
# Shared, purely-visual building blocks for the Disaster / Emergency panels
# so the Citizen, Officer and Admin dashboards render this section with one
# identical premium design language. No business logic lives here - every
# function below only arranges labels/frames the caller already had.
# ============================================================================
def disaster_title_card(parent, title, subtitle=None, icon="\U0001F6A8"):
    """Premium header/title card for a Disaster / Emergency section:
    emergency-themed icon badge + section title, generous spacing."""
    header = card(parent, radius=RADIUS, fg_color=CARD_ALT, border_color=BORDER_STRONG)
    row = ctk.CTkFrame(header, fg_color="transparent")
    row.pack(fill="x", padx=20, pady=18)
    ctk.CTkLabel(row, text=icon, font=(FONT_FAMILY, 24), text_color=DANGER,
                 fg_color=ACCENT_SOFT, corner_radius=RADIUS_SM,
                 width=52, height=52).pack(side="left", padx=(0, 16))
    section_title(row, title, subtitle).pack(side="left", fill="x", expand=True)
    return header


def disaster_status_badge(parent, label, color, subtitle=None):
    """Large, color-coded severity status badge used by every Disaster /
    Emergency panel (Citizen, Officer, Admin) for one consistent look."""
    wrap = card(parent, radius=RADIUS_SM, fg_color=CARD_ALT, border_color=color, border_width=2)
    inner = ctk.CTkFrame(wrap, fg_color="transparent")
    inner.pack(fill="x", padx=18, pady=14)
    ctk.CTkLabel(inner, text="\u25CF", font=(FONT_FAMILY, 20), text_color=color,
                 width=26).pack(side="left", padx=(0, 8))
    text_col = ctk.CTkFrame(inner, fg_color="transparent")
    text_col.pack(side="left", fill="x", expand=True)
    ctk.CTkLabel(text_col, text=label, font=FONT_H2, text_color=color, anchor="w").pack(anchor="w")
    if subtitle:
        ctk.CTkLabel(text_col, text=subtitle, font=FONT_SMALL, text_color=TEXT_MUTED,
                     anchor="w").pack(anchor="w", pady=(2, 0))
    return wrap


def alert_info_card(parent, icon, title, body=None, meta=None, color=DANGER):
    """Premium information card for a single alert / announcement item:
    icon badge + title, wrapped body copy, optional small meta line."""
    c = card(parent, radius=RADIUS_SM, fg_color=CARD, border_color=color)
    bind_hover(c, base_border=color, hover_border=ACCENT)
    top = ctk.CTkFrame(c, fg_color="transparent")
    top.pack(fill="x", padx=16, pady=(14, 4))
    ctk.CTkLabel(top, text=icon, font=(FONT_FAMILY, 16), text_color=color,
                 fg_color=ACCENT_SOFT, corner_radius=16, width=32, height=32).pack(side="left", padx=(0, 10))
    ctk.CTkLabel(top, text=title, font=FONT_BODY_BOLD, text_color=TEXT,
                 anchor="w", justify="left", wraplength=760).pack(side="left", fill="x", expand=True)
    if body:
        ctk.CTkLabel(c, text=body, font=FONT_BODY, text_color=TEXT_MUTED, wraplength=760,
                     justify="left", anchor="w").pack(anchor="w", padx=16, pady=(0, 4 if meta else 14))
    if meta:
        ctk.CTkLabel(c, text=meta, font=FONT_SMALL, text_color=TEXT_FAINT,
                     anchor="w").pack(anchor="w", padx=16, pady=(0, 14))
    return c


def stat_mini_card(parent, icon, label, value, color=None):
    """Small icon + value + label metric card, used for Disaster/Emergency
    summary rows (matches the existing weather-metrics cell styling)."""
    color = color or ACCENT
    cell = card(parent, radius=RADIUS_SM, fg_color=CARD_ALT, border_color=BORDER)
    bind_hover(cell, base_border=BORDER, hover_border=GLOW_BORDER)
    ctk.CTkLabel(cell, text=icon, font=(FONT_FAMILY, 16), text_color=color,
                 fg_color=ACCENT_SOFT, corner_radius=15, width=30, height=30).pack(pady=(12, 4))
    ctk.CTkLabel(cell, text=str(value), font=FONT_BODY_BOLD, text_color=TEXT).pack()
    ctk.CTkLabel(cell, text=label, font=FONT_SMALL, text_color=TEXT_MUTED).pack(pady=(2, 12))
    return cell
