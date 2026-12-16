"""
id_generator.py
----------------
Generates human-readable unique IDs for users, complaints, suggestions,
officers, schemes, and alerts. Uses a timestamp + short random suffix
so IDs stay unique even without a central counter, while remaining
short enough to show comfortably in the GUI.
"""

import random
import string
import time


def _random_suffix(length: int = 4) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=length))


def _timestamp_code() -> str:
    return time.strftime("%y%m%d%H%M%S")


def generate_user_id() -> str:
    return f"CIV-{_timestamp_code()}-{_random_suffix()}"


def generate_officer_id() -> str:
    return f"OFC-{_timestamp_code()}-{_random_suffix()}"


def generate_complaint_id() -> str:
    return f"CMP-{_timestamp_code()}-{_random_suffix()}"


def generate_suggestion_id() -> str:
    return f"SUG-{_timestamp_code()}-{_random_suffix()}"


def generate_generic_id(prefix: str = "ID") -> str:
    return f"{prefix}-{_timestamp_code()}-{_random_suffix()}"
