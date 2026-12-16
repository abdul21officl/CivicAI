"""
validators.py
-------------
Small, dependency-free validation helpers used by the Registration
and Login screens.
"""

import re

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
MOBILE_REGEX = re.compile(r"^[6-9]\d{9}$")  # simple 10-digit Indian mobile pattern
PINCODE_REGEX = re.compile(r"^\d{6}$")  # 6-digit Indian PIN code


def is_valid_email(email: str) -> bool:
    return bool(EMAIL_REGEX.match(email.strip()))


def is_valid_mobile(mobile: str) -> bool:
    return bool(MOBILE_REGEX.match(mobile.strip()))


def is_non_empty(value: str) -> bool:
    return bool(value and value.strip())


def is_valid_password(password: str) -> bool:
    """At least 6 characters - kept simple for a student demo."""
    return bool(password) and len(password) >= 6


def is_valid_pincode(pincode: str) -> bool:
    """PIN code is optional, but if provided it must be 6 digits."""
    return bool(PINCODE_REGEX.match(pincode.strip()))


def validate_complaint_form(data: dict):
    """
    Validate the "File Complaint" form dict.
    Returns (is_valid: bool, errors: list[str]).
    Full Address and Description are mandatory; Landmark and Pincode
    are optional (Pincode is format-checked only if supplied).
    """
    errors = []

    if not is_non_empty(data.get("description", "")):
        errors.append("Complaint Description is required.")
    if not is_non_empty(data.get("full_address", "")):
        errors.append("Full Address is required.")
    pincode = data.get("pincode", "")
    if pincode and not is_valid_pincode(pincode):
        errors.append("Pincode must be a valid 6-digit number.")

    return (len(errors) == 0, errors)


def validate_registration_form(data: dict):
    """
    Validate the registration dict.
    Returns (is_valid: bool, errors: list[str])
    """
    errors = []

    if not is_non_empty(data.get("full_name", "")):
        errors.append("Full Name is required.")
    if not is_valid_mobile(data.get("mobile", "")):
        errors.append("Enter a valid 10-digit mobile number.")
    if data.get("whatsapp") and not is_valid_mobile(data.get("whatsapp", "")):
        errors.append("Enter a valid 10-digit WhatsApp number.")
    if not is_valid_email(data.get("email", "")):
        errors.append("Enter a valid email address.")
    if not is_non_empty(data.get("district", "")):
        errors.append("District is required.")
    if not is_non_empty(data.get("taluk", "")):
        errors.append("Taluk is required.")
    if not is_non_empty(data.get("village_city", "")):
        errors.append("Village/City is required.")
    if not is_valid_password(data.get("password", "")):
        errors.append("Password must be at least 6 characters.")

    return (len(errors) == 0, errors)
