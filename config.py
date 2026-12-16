"""
config.py
----------
Central configuration for the CivicAI application.
Keep all constants, paths, and settings here so the rest of the
codebase never hardcodes values.
"""

import os
import sys

# ---------------------------------------------------------------------------
# BASE PATHS
# ---------------------------------------------------------------------------
# APP_DIR: read-only application resources (assets, seed data). In a
# PyInstaller EXE this is the bundle's extraction folder (sys._MEIPASS);
# in source form it's just this file's folder. Never write here.
if getattr(sys, "frozen", False):
    APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

# USER_DATA_DIR: writable, persistent per-user data (database, uploads).
# Must NOT be the PyInstaller extraction folder - that folder is temporary
# and is deleted every time the EXE closes, which was silently wiping the
# database on every restart. Use a stable per-user folder instead.
if getattr(sys, "frozen", False):
    USER_DATA_DIR = os.path.join(os.environ["LOCALAPPDATA"], "CivicAI")
    os.makedirs(USER_DATA_DIR, exist_ok=True)
else:
    USER_DATA_DIR = os.path.dirname(os.path.abspath(__file__))

# Kept for backward compatibility - any other code still referencing
# BASE_DIR continues to resolve to the application resource folder.
BASE_DIR = APP_DIR

DATABASE_PATH = os.path.join(USER_DATA_DIR, "database", "civicai.db")
ASSETS_DIR = os.path.join(APP_DIR, "assets")
DATA_DIR = os.path.join(APP_DIR, "data")

UPLOADS_DIR = os.path.join(USER_DATA_DIR, "uploads")
UPLOAD_SUBDIRS = {
    "image": os.path.join(UPLOADS_DIR, "images"),
    "video": os.path.join(UPLOADS_DIR, "videos"),
    "pdf": os.path.join(UPLOADS_DIR, "pdfs"),
    "document": os.path.join(UPLOADS_DIR, "docs"),
    "voice": os.path.join(UPLOADS_DIR, "voice"),
    "before_after": os.path.join(UPLOADS_DIR, "before_after"),
}

for _path in list(UPLOAD_SUBDIRS.values()):
    os.makedirs(_path, exist_ok=True)

# ---------------------------------------------------------------------------
# APP INFO
# ---------------------------------------------------------------------------
APP_NAME = "CivicAI"
APP_TAGLINE = "AI Powered Smart Citizen & Governance Platform"
APP_VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# THEME (CustomTkinter)
# ---------------------------------------------------------------------------
APPEARANCE_MODE = "light"          # "light" / "dark" / "system"
COLOR_THEME = "blue"               # customtkinter built-in theme

# --- Premium palette (v2 UI redesign - values only, every existing name
#     is preserved so no other file needs to change) ---
PRIMARY_COLOR = "#4F46E5"          # Premium Indigo (brand primary)
PRIMARY_DARK = "#3730A3"
PRIMARY_LIGHT = "#EEF2FF"
ACCENT_PURPLE = "#7C3AED"          # "AI" accent used for chatbot / smart features
ACCENT_PURPLE_LIGHT = "#F3E8FF"
SECONDARY_COLOR = "#16A34A"        # Success green
SECONDARY_DARK = "#15803D"
DANGER_COLOR = "#DC2626"
DANGER_LIGHT = "#FEE2E2"
WARNING_COLOR = "#F59E0B"
WARNING_LIGHT = "#FEF3C7"
INFO_COLOR = "#0EA5E9"
BG_COLOR = "#F6F7FB"
CARD_BG = "#FFFFFF"
CARD_ALT_BG = "#F9FAFC"
TEXT_DARK = "#111827"
TEXT_MUTED = "#6B7280"
TEXT_FAINT = "#9CA3AF"
BORDER_COLOR = "#E7E9F0"
SIDEBAR_BG = "#14142B"
SIDEBAR_HOVER = "#232342"
SIDEBAR_ACTIVE = "#4F46E5"

WINDOW_WIDTH = 1200
WINDOW_HEIGHT = 720

# ---------------------------------------------------------------------------
# SMTP EMAIL SETTINGS (Gmail SMTP - fill these in with a real sender account)
# ---------------------------------------------------------------------------
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
SMTP_SENDER_EMAIL = "tvkabdul07@gmail.com"
SMTP_SENDER_PASSWORD = "hlhh mjvg wcrx gtes"      # Use a Gmail App Password, not your real password
SMTP_ENABLED = True  # Set True once real Gmail credentials are configured above

# Administrator email - receives a notification for every new registration
# and every complaint submitted
ADMIN_EMAIL = "tvkabdul07@gmail.com"

# ---------------------------------------------------------------------------
# ROLES
# ---------------------------------------------------------------------------
ROLE_CITIZEN = "citizen"
ROLE_OFFICER = "officer"
ROLE_ADMIN = "admin"

# ---------------------------------------------------------------------------
# COMPLAINT SETTINGS
# ---------------------------------------------------------------------------
COMPLAINT_CATEGORIES = [
    "Road Damage",
    "Garbage",
    "Water Leakage",
    "Drainage",
    "Street Light",
    "Electricity",
    "Traffic Signal",
    "Tree Fallen",
    "Public Property Damage",
    "Others",
]

CATEGORY_DEPARTMENT_MAP = {
    "Road Damage": "Public Works Department (PWD)",
    "Garbage": "Municipal Sanitation Department",
    "Water Leakage": "Water Board",
    "Drainage": "Municipal Drainage Department",
    "Street Light": "Electricity Board (EB)",
    "Electricity": "Electricity Board (EB)",
    "Traffic Signal": "Traffic Police Department",
    "Tree Fallen": "Forest / Municipal Department",
    "Public Property Damage": "Municipality / Revenue Department",
    "Others": "General Administration Office",
}

COMPLAINT_STATUSES = [
    "Received",
    "Verified",
    "Assigned",
    "In Progress",
    "Completed",
]

SEVERITY_LEVELS = ["Low", "Medium", "High", "Critical"]
PRIORITY_LEVELS = ["Low", "Medium", "High", "Urgent"]

FAKE_COMPLAINT_LABELS = ["Genuine", "Needs Verification", "Suspicious"]

SUGGESTION_TYPES = [
    "Bus Stop",
    "Library",
    "CCTV",
    "Park",
    "Public Toilet",
    "Speed Breaker",
    "Traffic Signal",
]

EMERGENCY_NUMBERS = {
    "Police": "100",
    "Fire": "101",
    "Ambulance": "108",
    "Women Helpline": "1091",
    "Child Helpline": "1098",
}

# ---------------------------------------------------------------------------
# DISASTER ALERT MODULE - PALANI (fixed city, v2 redesign)
# ---------------------------------------------------------------------------
# This build is dedicated to Palani, Tamil Nadu. The Disaster Alert page no
# longer asks the citizen to pick a city/district - the map and live weather
# are always centered on Palani. Location permission is used ONLY to decide
# whether the live weather auto-refreshes; it never changes the city.
PALANI_CITY_NAME = "Palani"
PALANI_DISTRICT = "Dindigul"
PALANI_STATE = "Tamil Nadu"
PALANI_LATITUDE = 10.4499
PALANI_LONGITUDE = 77.5385
PALANI_MAP_DEFAULT_ZOOM = 13

# Real weather providers - pick one via WEATHER_PROVIDER.
# "open_meteo" needs no signup/API key (works out of the box).
# "openweathermap" / "weatherapi" require a real key supplied through an
# environment variable (.env) - NEVER hardcode a key here.
WEATHER_PROVIDER = os.getenv("WEATHER_PROVIDER", "open_meteo").strip().lower()
OPENWEATHERMAP_API_KEY = os.getenv("OPENWEATHERMAP_API_KEY", "").strip()
WEATHERAPI_API_KEY = os.getenv("WEATHERAPI_API_KEY", "").strip()
WEATHER_REQUEST_TIMEOUT_SECONDS = 6

# Disaster status levels shown on the Disaster Alert page, controlled from
# the Admin Dashboard.
DISASTER_STATUS_LEVELS = {
    "NORMAL": {"label": "🟢 NORMAL", "color": SECONDARY_COLOR},
    "WARNING": {"label": "🟡 WARNING", "color": WARNING_COLOR},
    "FLOOD ALERT": {"label": "🟠 FLOOD ALERT", "color": "#F97316"},
    "CYCLONE ALERT": {"label": "🔴 CYCLONE ALERT", "color": DANGER_COLOR},
}