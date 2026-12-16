"""
theme_settings_widget.py
-------------------------
Single, shared "Theme Mode" settings card (Light / Dark / System Default),
reused by the Citizen, Officer, and Admin dashboards so there is exactly
one implementation of the theme-selection UI in the whole app - no
per-dashboard copy/paste.

This module owns no theme state itself. It is a thin UI layer on top of
the existing utils/theme_manager.py, which already:
  - persists the chosen mode (get_saved_mode / save_mode), and
  - applies it to CustomTkinter + the shared gui/dashboard_theme.py
    palette (apply_mode).

Because gui/dashboard_theme.py's colors (dt.CARD, dt.TEXT, dt.PRIMARY, ...)
are the single palette every dashboard already renders with, changing the
Theme Mode from ANY dashboard changes colors everywhere, automatically,
with no per-page work required - the existing layout/structure of every
page is untouched; only the palette values change.
"""

import customtkinter as ctk

from gui import dashboard_theme as dt
from utils.theme_manager import get_saved_mode, save_mode, apply_mode


def build_theme_settings_card(parent, app_window):
    """
    Builds (but does not pack/grid) a card containing the Theme Mode
    selector and returns it, so the caller can place it like any other
    card on their page (`.pack(...)` / `.grid(...)`).

    `app_window` must be the root CivicAIApp instance (i.e. `self.master`
    from within a dashboard frame) - it exposes `refresh_theme()`, which
    rebuilds whichever dashboard is currently visible so the new colors
    apply immediately across the entire running app, on every page, with
    no restart and no re-login required.
    """
    card = dt.card(parent, fg_color=dt.CARD, border_color=dt.BORDER)

    ctk.CTkLabel(card, text="\U0001F3A8 Theme Mode", font=dt.FONT_BODY_BOLD,
                 text_color=dt.TEXT).pack(anchor="w", padx=16, pady=(14, 4))
    ctk.CTkLabel(
        card,
        text="Choose how CivicAI looks. Your selection is saved to your "
             "account and loads automatically the next time you log in.",
        font=dt.FONT_SMALL, text_color=dt.TEXT_MUTED, wraplength=760, justify="left",
    ).pack(anchor="w", padx=16, pady=(0, 10))

    btn_row = ctk.CTkFrame(card, fg_color="transparent")
    btn_row.pack(anchor="w", padx=16, pady=(0, 16))

    def _change_mode(mode):
        """Saves the chosen Theme Mode permanently and applies it to the
        whole running app immediately (no restart required)."""
        save_mode(mode)
        apply_mode(mode)
        if hasattr(app_window, "refresh_theme"):
            app_window.refresh_theme()
        # refresh_theme() rebuilds whichever dashboard is currently on
        # screen (see main.py), which destroys this very widget - no need
        # to redraw the buttons here afterward.

    current_mode = get_saved_mode()
    for mode_label in ("Light", "Dark", "System Default"):
        is_active = (mode_label == current_mode)
        ctk.CTkButton(
            btn_row, text=("\u2713  " if is_active else "") + mode_label,
            width=150, height=38, corner_radius=dt.RADIUS_SM, font=dt.FONT_BUTTON,
            fg_color=dt.PRIMARY if is_active else "transparent",
            hover_color=dt.PRIMARY_DARK if is_active else dt.CARD_HOVER,
            text_color="white" if is_active else dt.TEXT,
            border_width=1, border_color=dt.PRIMARY if is_active else dt.BORDER_STRONG,
            command=lambda m=mode_label: _change_mode(m),
        ).pack(side="left", padx=(0, 8))

    return card
