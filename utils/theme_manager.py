"""
theme_manager.py
-----------------
Persists and applies the app's Theme Mode setting (Light / Dark / System
Default). Reuses the existing app_settings key/value table in
database/db_manager.py and the existing shared dashboard palette in
gui/dashboard_theme.py - it only coordinates between the two.

Never raises: a failure to read/write the saved preference (e.g. on the
very first run before the table has data) just falls back to the default
mode, so the app never crashes because of a theme-loading problem.
"""

import customtkinter as ctk

from database.db_manager import get_db
from gui import dashboard_theme as dt

THEME_SETTING_KEY = "theme_mode"
VALID_MODES = ("Light", "Dark", "System Default")
DEFAULT_MODE = "Dark"  # matches the app's original/current look exactly


def get_saved_mode() -> str:
    """Returns the persisted Theme Mode ('Light' / 'Dark' / 'System Default')."""
    try:
        value = get_db().get_setting(THEME_SETTING_KEY, DEFAULT_MODE)
        return value if value in VALID_MODES else DEFAULT_MODE
    except Exception as e:
        print(f"[THEME ERROR] Could not read saved theme, using default: {e}")
        return DEFAULT_MODE


def save_mode(mode: str):
    """Persists the chosen Theme Mode so it automatically loads next launch."""
    if mode not in VALID_MODES:
        return
    try:
        get_db().set_setting(THEME_SETTING_KEY, mode)
    except Exception as e:
        print(f"[THEME ERROR] Could not save theme preference: {e}")


def _resolve_effective_mode(mode: str) -> str:
    """Resolves 'System Default' to an effective 'light'/'dark' value using
    CustomTkinter's own OS dark-mode detection. Falls back to 'dark' (the
    app's original look) if detection is unavailable for any reason."""
    if mode == "Light":
        return "light"
    if mode == "Dark":
        return "dark"
    # System Default
    try:
        ctk.set_appearance_mode("system")
        detected = ctk.get_appearance_mode()  # "Light" or "Dark"
        return "light" if detected == "Light" else "dark"
    except Exception as e:
        print(f"[THEME ERROR] Could not detect system theme, defaulting to dark: {e}")
        return "dark"


def apply_mode(mode: str):
    """
    Applies a Theme Mode ('Light' / 'Dark' / 'System Default') to the shared
    dashboard palette and to CustomTkinter's own appearance mode. Does not
    rebuild any already-visible screen - call CivicAIApp.refresh_theme()
    afterwards for that.
    """
    if mode not in VALID_MODES:
        mode = DEFAULT_MODE
    effective = _resolve_effective_mode(mode)
    try:
        ctk.set_appearance_mode(effective)
    except Exception as e:
        print(f"[THEME ERROR] Could not set CustomTkinter appearance mode: {e}")
    dt.set_mode(effective)
