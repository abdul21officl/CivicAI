"""
weather_service.py
-------------------
Fetches real live weather for Palani using the configured provider.

Providers:
- open_meteo: Free, no API key required.
- openweathermap: Requires a valid API key.

Returns real weather data or None on failure.
Never invents weather values.
"""

from datetime import datetime
from typing import Optional
import time

import requests
import config


_WMO_CONDITIONS = {
    0: "Clear Sky",
    1: "Mainly Clear",
    2: "Partly Cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing Rime Fog",
    51: "Light Drizzle",
    53: "Drizzle",
    55: "Dense Drizzle",
    56: "Light Freezing Drizzle",
    57: "Freezing Drizzle",
    61: "Light Rain",
    63: "Rain",
    65: "Heavy Rain",
    66: "Light Freezing Rain",
    67: "Freezing Rain",
    71: "Light Snow",
    73: "Snow",
    75: "Heavy Snow",
    77: "Snow Grains",
    80: "Light Showers",
    81: "Showers",
    82: "Violent Showers",
    85: "Light Snow Showers",
    86: "Snow Showers",
    95: "Thunderstorm",
    96: "Thunderstorm w/ Hail",
    99: "Severe Thunderstorm",
}


def _condition_from_wmo(code) -> str:
    try:
        return _WMO_CONDITIONS.get(int(code), "Unknown")
    except (TypeError, ValueError):
        return "Unknown"


def _nearest_hour_index(hourly_times):
    """Find the hourly timestamp closest to the current local time."""
    now = datetime.now()
    best_idx = 0
    best_diff = None

    for idx, ts in enumerate(hourly_times or []):
        try:
            dt = datetime.fromisoformat(ts)
        except (ValueError, TypeError):
            continue

        diff = abs((dt - now).total_seconds())

        if best_diff is None or diff < best_diff:
            best_idx = idx
            best_diff = diff

    return best_idx


def _get_json_with_retry(url, params, attempts=3):
    """
    Fetch JSON, retrying connection resets / timeouts (e.g. WinError 10054)
    up to `attempts` times with a short back-off (1s, then 2s).
    HTTP errors and bad JSON are not retried and propagate to the caller.
    Raises the final error if every attempt fails.
    """
    timeout = getattr(config, "WEATHER_REQUEST_TIMEOUT_SECONDS", 10)
    last_error = None

    for attempt in range(attempts):
        try:
            response = requests.get(url, params=params, timeout=timeout)
            response.raise_for_status()
            return response.json()

        except (requests.ConnectionError, requests.Timeout) as error:
            last_error = error

            if attempt < attempts - 1:
                time.sleep(1 + attempt)

    raise last_error


def _fetch_open_meteo() -> Optional[dict]:
    """Fetch real live weather for Palani from Open-Meteo."""
    try:
        data = _get_json_with_retry(
            "https://api.open-meteo.com/v1/forecast",
            {
                "latitude": config.PALANI_LATITUDE,
                "longitude": config.PALANI_LONGITUDE,
                "current": (
                    "temperature_2m,relative_humidity_2m,"
                    "apparent_temperature,precipitation,weather_code,"
                    "surface_pressure,wind_speed_10m"
                ),
                "hourly": (
                    "uv_index,visibility,precipitation_probability"
                ),
                "timezone": "auto",
            },
        )

        if not isinstance(data, dict):
            return None

        current = data.get("current") or {}
        hourly = data.get("hourly") or {}

        if not current:
            print("[WEATHER SERVICE] No current weather data received.")
            return None

        idx = _nearest_hour_index(hourly.get("time"))

        def _hourly_value(key):
            values = hourly.get(key) or []
            return values[idx] if idx < len(values) else None

        visibility_m = _hourly_value("visibility")

        return {
            "temperature_c": current.get("temperature_2m"),
            "feels_like_c": current.get("apparent_temperature"),
            "condition": _condition_from_wmo(
                current.get("weather_code")
            ),
            "humidity_pct": current.get("relative_humidity_2m"),
            "wind_speed_kmh": current.get("wind_speed_10m"),
            "rain_chance_pct": _hourly_value(
                "precipitation_probability"
            ),
            "uv_index": _hourly_value("uv_index"),
            "pressure_hpa": current.get("surface_pressure"),
            "visibility_km": (
                round(visibility_m / 1000, 1)
                if isinstance(visibility_m, (int, float))
                else None
            ),
            "updated_at": datetime.now().isoformat(
                timespec="seconds"
            ),
            "source": "Open-Meteo",
        }

    except (
        requests.RequestException,
        ValueError,
        KeyError,
        TypeError,
    ) as error:
        print(
            f"[WEATHER SERVICE] Open-Meteo fetch failed: {error}"
        )
        return None


def _fetch_openweathermap() -> Optional[dict]:
    """Fetch real live weather from OpenWeatherMap."""
    api_key = getattr(config, "OPENWEATHERMAP_API_KEY", None)

    if not api_key:
        print(
            "[WEATHER SERVICE] OpenWeatherMap API key is not configured."
        )
        return None

    try:
        data = _get_json_with_retry(
            "https://api.openweathermap.org/data/2.5/weather",
            {
                "lat": config.PALANI_LATITUDE,
                "lon": config.PALANI_LONGITUDE,
                "appid": api_key,
                "units": "metric",
            },
        )

        if not isinstance(data, dict):
            return None

        main = data.get("main") or {}
        wind = data.get("wind") or {}
        weather_list = data.get("weather") or [{}]
        weather_item = weather_list[0] or {}

        visibility_m = data.get("visibility")

        return {
            "temperature_c": main.get("temp"),
            "feels_like_c": main.get("feels_like"),
            "condition": weather_item.get("main", "Unknown"),
            "humidity_pct": main.get("humidity"),
            "wind_speed_kmh": (
                wind.get("speed", 0) * 3.6
                if wind.get("speed") is not None
                else None
            ),
            "rain_chance_pct": None,
            "uv_index": None,
            "pressure_hpa": main.get("pressure"),
            "visibility_km": (
                round(visibility_m / 1000, 1)
                if isinstance(visibility_m, (int, float))
                else None
            ),
            "updated_at": datetime.now().isoformat(
                timespec="seconds"
            ),
            "source": "OpenWeatherMap",
        }

    except (
        requests.RequestException,
        ValueError,
        KeyError,
        TypeError,
    ) as error:
        print(
            f"[WEATHER SERVICE] OpenWeatherMap fetch failed: {error}"
        )
        return None


def fetch_live_palani_weather() -> Optional[dict]:
    """
    Fetch real live weather for Palani using the configured provider.
    Returns None if the request fails for ANY reason (never raises).
    The caller should use the existing cached reading if available.
    """
    provider = getattr(config, "WEATHER_PROVIDER", "open_meteo")

    try:
        if provider == "openweathermap":
            return _fetch_openweathermap()

        return _fetch_open_meteo()

    except Exception as error:
        print(f"[WEATHER SERVICE] Unexpected weather error: {error}")
        return None
