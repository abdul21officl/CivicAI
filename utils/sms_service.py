"""
sms_service.py
---------------
Sends transactional SMS notifications (registration confirmation to the
citizen, registration alert to the administrator) via an SMS Gateway.

Two gateways are supported, selected via config.SMS_GATEWAY:
  - "fast2sms" (default) - simple REST API, sent via `requests`
    (already a project dependency, no extra install needed).
  - "twilio"              - imported lazily inside _send_via_twilio() so
                             the `twilio` package is only required if this
                             gateway is actually selected.

If config.SMS_ENABLED is False (default, since no real API key is
supplied for this academic project), SMS sending is "simulated" -
printed to console, logged in the notifications_log table, and reported
back as queued - so the rest of the app still works end-to-end during
a demo, exactly like utils/email_service.py does for email.
"""

import config


def send_sms(to_mobile: str, message: str) -> bool:
    """
    Send an SMS notification.
    Returns True if the SMS was sent (or successfully simulated/queued).
    """
    if not to_mobile:
        return False

    if not config.SMS_ENABLED:
        # Simulation mode - safe default for a student project demo.
        print("=" * 60)
        print("[SIMULATED SMS - SMS_ENABLED is False in config.py]")
        print(f"To     : {to_mobile}")
        print(f"Message:\n{message}")
        print("SMS notification queued (Future Integration)")
        print("=" * 60)
        _log_notification(to_mobile, message, status="simulated")
        return True

    try:
        if config.SMS_GATEWAY == "twilio":
            _send_via_twilio(to_mobile, message)
        else:
            _send_via_fast2sms(to_mobile, message)

        _log_notification(to_mobile, message, status="sent")
        return True

    except Exception as e:
        print(f"[SMS ERROR] Could not send SMS to {to_mobile}: {e}")
        _log_notification(to_mobile, message, status=f"failed: {e}")
        return False


def _send_via_fast2sms(to_mobile: str, message: str):
    """Sends an SMS via the Fast2SMS REST API using `requests`."""
    import requests

    response = requests.post(
        "https://www.fast2sms.com/dev/bulkV2",
        headers={"authorization": config.FAST2SMS_API_KEY},
        data={
            "route": "q",
            "message": message,
            "language": "english",
            "flash": 0,
            "numbers": to_mobile,
            "sender_id": config.FAST2SMS_SENDER_ID,
        },
        timeout=15,
    )
    response.raise_for_status()
    result = response.json()
    if not result.get("return", False):
        raise RuntimeError(f"Fast2SMS API error: {result}")


def _send_via_twilio(to_mobile: str, message: str):
    """Sends an SMS via the Twilio API. Requires the `twilio` package."""
    from twilio.rest import Client  # local import - only needed if this gateway is used

    client = Client(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)
    client.messages.create(body=message, from_=config.TWILIO_FROM_NUMBER, to=f"+91{to_mobile}")


def _log_notification(to_mobile, message, status):
    """Record every SMS attempt in the database for auditing (same table email uses)."""
    try:
        from database.db_manager import get_db

        get_db().execute(
            """INSERT INTO notifications_log (user_id, channel, subject, message, status)
               VALUES (?,?,?,?,?)""",
            (to_mobile, "sms", "SMS Notification", message, status),
        )
    except Exception as e:
        print(f"[LOG ERROR] {e}")


# ---------------------------------------------------------------------------
# HIGH-LEVEL HELPERS (used by registration_screen.py)
# ---------------------------------------------------------------------------
def send_registration_sms(mobile: str, full_name: str) -> bool:
    """Confirmation SMS sent to the newly registered citizen."""
    message = (
        f"Hello {full_name},\n"
        f"Welcome to {config.APP_NAME}!\n"
        f"Your account has been created successfully.\n"
        f"Thank you for registering with {config.APP_NAME}."
    )
    return send_sms(mobile, message)


def send_admin_registration_alert_sms(full_name: str, mobile: str) -> bool:
    """Notification SMS sent to the administrator whenever a new citizen registers."""
    message = (
        f"New User Registration\n"
        f"Name: {full_name}\n"
        f"Mobile: {mobile}\n"
        f"Registration completed successfully."
    )
    return send_sms(config.ADMIN_MOBILE_NUMBER, message)
