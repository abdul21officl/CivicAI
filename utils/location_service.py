"""
location_service.py
--------------------
"Live location" detection for the Disaster Alerts module.

CivicAI is a CustomTkinter DESKTOP application, so there is no browser
Geolocation API / mobile GPS permission prompt available to it. The
closest equivalent on desktop is IP-based geolocation: we ask the user
for permission (a real, explicit Yes/No prompt shown when the app
starts - see request_location_permission()) and, if granted, resolve
an approximate District/Taluk from the machine's public IP address
using a free geolocation lookup.

Design goals:
- Never crash and never block the UI for long: a short network
  timeout is used, and any failure (no internet, API down, permission
  denied) simply returns None so the caller can fall back to the
  citizen's registered District/Taluk, per the requirement:
    "If live location cannot be detected, automatically use the
     District and Taluk selected during registration."
"""

import requests
from typing import Optional

_REQUEST_TIMEOUT_SECONDS = 4


def request_location_permission(parent=None) -> bool:
    """
    Ask the user for permission to detect their live location.
    Shown once when the application starts. Returns True/False.
    """
    try:
        from tkinter import messagebox  # local import: keeps this module usable in non-GUI contexts
        return bool(messagebox.askyesno(
            "Allow Location Access",
            "CivicAI would like to detect your current location so it can show "
            "Disaster Alerts relevant to your area.\n\n"
            "Allow location detection?",
            parent=parent,
        ))
    except Exception as e:
        print(f"[LOCATION PERMISSION WARNING] Could not show permission dialog: {e}")
        return False


def detect_current_location() -> Optional[dict]:
    """
    Best-effort detection of the user's current District/Taluk via
    IP-based geolocation. Returns a dict like:
        {"district": "Chennai", "taluk": "Egmore", "city": "Chennai", "region": "Tamil Nadu"}
    or None if detection is not possible (no internet, API failure, etc).

    Note: IP geolocation is only approximate (city/region-level, not a
    precise GPS fix), and "taluk" is rarely available from IP lookups,
    so it may come back empty even when district detection succeeds.
    """
    try:
        response = requests.get("https://ipapi.co/json/", timeout=_REQUEST_TIMEOUT_SECONDS)
        if response.status_code != 200:
            return None
        data = response.json()
        if data.get("error"):
            return None

        city = (data.get("city") or "").strip()
        region = (data.get("region") or "").strip()

        if not city and not region:
            return None

        return {
            "district": city or region,
            "taluk": "",  # IP geolocation cannot resolve taluk-level detail
            "city": city,
            "region": region,
        }
    except Exception as e:
        print(f"[LOCATION DETECTION NOTICE] Could not detect live location right now: {e}")
        return None


def resolve_effective_location(user, permission_granted: bool) -> dict:
    """
    Combines live detection (if permission was granted and detection
    succeeds) with the citizen's registered District/Taluk fallback.
    Always returns a usable dict:
        {"district": ..., "taluk": ..., "source": "live" | "registered"}
    """
    if permission_granted:
        live = detect_current_location()
        if live and live.get("district"):
            return {
                "district": live["district"],
                "taluk": live.get("taluk") or (user.taluk if user else ""),
                "source": "live",
            }

    # Fallback: District/Taluk selected during registration.
    return {
        "district": user.district if user else "",
        "taluk": user.taluk if user else "",
        "source": "registered",
    }
