"""
email_service.py
-----------------
Sends transactional emails (registration confirmation, admin alerts,
complaint confirmation, complaint status updates) via real Gmail SMTP
using Python's built-in smtplib/email libraries only - no external
web framework or 3rd-party mail SDK.

If SMTP_ENABLED is False in config.py (default, since no real Gmail
credentials are supplied for this academic project), emails are
"simulated" - printed to console and logged in the notifications_log
table - so the rest of the app still works end-to-end during a demo.

If a real send fails (bad credentials, no internet, Gmail rejects it,
etc.) the error is caught, logged, and reported back as False - it
never raises, so the application never crashes because of email.
"""

import smtplib
import ssl
import os
import sys
import mimetypes
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email import encoders

# Ensures config.py (at the project root) resolves correctly no matter
# which directory this module is imported/run from - mirrors the same
# safe pattern already used in database/db_manager.py.
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

# ---------------------------------------------------------------------------
# ATTACHMENTS
# ---------------------------------------------------------------------------
# File types the app promises to support as email attachments. Anything a
# citizen uploads that isn't one of these is safely skipped (logged, never
# raised) rather than attached as an unknown blob.
SUPPORTED_ATTACHMENT_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".pdf", ".doc", ".docx", ".mp4",
}


def _collect_attachments(*paths) -> list:
    """
    Normalize a mix of individual paths and lists/tuples of paths (as used
    across the complaint's several *_path fields) into a single flat list
    of attachment paths that are safe to send: skips None/blank entries,
    files that no longer exist on disk, and unsupported extensions. Never
    raises - a missing or unsupported file is simply left out (and logged)
    so a bad attachment can never block the whole email.
    """
    flat = []
    for p in paths:
        if isinstance(p, (list, tuple, set)):
            flat.extend(p)
        else:
            flat.append(p)

    valid = []
    for path in flat:
        if not path:
            continue
        if not os.path.isfile(path):
            print(f"[EMAIL ATTACHMENT WARNING] File not found, skipping: {path}")
            continue
        ext = os.path.splitext(path)[1].lower()
        if ext not in SUPPORTED_ATTACHMENT_EXTENSIONS:
            print(f"[EMAIL ATTACHMENT WARNING] Unsupported file type, skipping: {path}")
            continue
        valid.append(path)
    return valid


def _attach_file(message: MIMEMultipart, file_path: str) -> None:
    """
    Attach a single file to an outgoing email as a proper MIME part (using
    the correct content type for images/PDF/Office docs/video, falling back
    to a generic binary type) so the Admin can open/download it directly
    from the email client. Any failure while reading/attaching this one
    file is caught and logged - it never raises, so one bad attachment
    can never take down the whole email send.
    """
    try:
        ctype, _encoding = mimetypes.guess_type(file_path)
        if ctype is None:
            ctype = "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)

        with open(file_path, "rb") as f:
            part = MIMEBase(maintype, subtype)
            part.set_payload(f.read())
        encoders.encode_base64(part)

        filename = os.path.basename(file_path)
        part.add_header("Content-Disposition", f'attachment; filename="{filename}"')
        message.attach(part)
    except Exception as e:
        print(f"[EMAIL ATTACHMENT ERROR] Could not attach {file_path}: {e}")


def send_email(to_email: str, subject: str, body: str, html_body: str = None,
                attachments: list = None) -> bool:
    """
    Send an email notification via Gmail SMTP.
    Returns True if the email was sent (or successfully simulated).
    Never raises - any failure (including a bad/incomplete config.py, or a
    problem building an attachment) is caught, the real error is printed to
    the console and logged, and False is returned - so the calling screen
    always shows an accurate success/failure message instead of crashing or
    lying about it.

    `body` is always the plain-text version (used for the simulated-mode
    console log and the notifications_log entry, and as the fallback
    part of the email for clients that can't render HTML). Pass
    `html_body` to additionally send a rich HTML version (e.g. for the
    Officer welcome email) - existing callers that don't pass it keep
    sending plain-text-only emails exactly as before.

    Pass `attachments` (a list of file paths) to send one or more files
    along with the email as proper MIME attachments - e.g. the photos/PDF/
    documents a citizen uploaded with a complaint. Paths that are missing
    or of an unsupported type are silently skipped (logged) rather than
    failing the whole send.
    """
    if not to_email:
        return False

    valid_attachments = _collect_attachments(*(attachments or []))

    try:
        if not config.SMTP_ENABLED:
            # Simulation mode - safe default for a student project demo.
            print("=" * 60)
            print("[SIMULATED EMAIL - SMTP_ENABLED is False in config.py]")
            print(f"To     : {to_email}")
            print(f"Subject: {subject}")
            print(f"Body   :\n{body}")
            if valid_attachments:
                names = ", ".join(os.path.basename(a) for a in valid_attachments)
                print(f"Attachments: {names}")
            print("=" * 60)
            _log_notification(to_email, subject, body, status="simulated")
            return True

        if config.SMTP_SENDER_EMAIL == "your_project_email@gmail.com" or \
                config.SMTP_SENDER_PASSWORD == "your_app_password":
            # SMTP_ENABLED is True but the placeholder credentials in
            # config.py were never replaced with a real Gmail account /
            # App Password - fail clearly instead of attempting (and
            # silently losing) a doomed login.
            raise RuntimeError(
                "SMTP_ENABLED is True but SMTP_SENDER_EMAIL / SMTP_SENDER_PASSWORD in config.py "
                "are still the placeholder values. Set them to a real Gmail address and a Gmail "
                "App Password (not your normal Gmail password)."
            )

        # "mixed" is the outer container whenever there are attachments (or
        # to keep the same shape regardless, which is simplest / safest).
        # The text part(s) go in first, then every attachment is appended
        # as its own MIME part.
        message = MIMEMultipart("mixed")
        message["From"] = config.SMTP_SENDER_EMAIL
        message["To"] = to_email
        message["Subject"] = subject

        if html_body:
            text_part = MIMEMultipart("alternative")
            text_part.attach(MIMEText(body, "plain"))
            text_part.attach(MIMEText(html_body, "html"))
            message.attach(text_part)
        else:
            message.attach(MIMEText(body, "plain"))

        for file_path in valid_attachments:
            _attach_file(message, file_path)

        context = ssl.create_default_context()
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as server:
            server.starttls(context=context)
            server.login(config.SMTP_SENDER_EMAIL, config.SMTP_SENDER_PASSWORD)
            server.sendmail(config.SMTP_SENDER_EMAIL, to_email, message.as_string())

        _log_notification(to_email, subject, body, status="sent")
        return True

    except Exception as e:
        # Real SMTP/config error, always printed to the console (never
        # swallowed) - and logged - so the calling screen can show a
        # friendly message instead of crashing or claiming success.
        print(f"[EMAIL ERROR] Could not send email to {to_email}: {e}")
        _log_notification(to_email, subject, body, status=f"failed: {e}")
        return False


def _log_notification(to_email, subject, body, status):
    """Record every notification attempt in the database for auditing."""
    try:
        from database.db_manager import get_db

        get_db().execute(
            """INSERT INTO notifications_log (user_id, channel, subject, message, status)
               VALUES (?,?,?,?,?)""",
            (to_email, "email", subject, body, status),
        )
    except Exception as e:
        print(f"[LOG ERROR] {e}")


# ---------------------------------------------------------------------------
# REGISTRATION EMAILS
# ---------------------------------------------------------------------------
def send_registration_email(to_email: str, full_name: str, user_id: str, password: str, registered_at: str = None) -> bool:
    """
    Welcome email sent to the newly registered citizen. Includes the User
    Name, User ID, Registered Email, and the exact password entered at
    registration, so the citizen has their full login credentials in hand.
    """
    if not registered_at:
        from datetime import datetime
        registered_at = datetime.now().strftime("%d-%b-%Y %I:%M %p")

    subject = f"\U0001F389 Welcome to {config.APP_NAME} - Account Created Successfully"
    body = (
        f"Hello {full_name},\n\n"
        f"Your {config.APP_NAME} account has been created successfully.\n\n"
        f"Account Details:\n"
        f"----------------------------------------\n"
        f"\U0001F464 Name      : {full_name}\n"
        f"\U0001F194 User ID   : {user_id}\n"
        f"\U0001F4E7 Email     : {to_email}\n"
        f"\U0001F511 Password  : {password}\n"
        f"----------------------------------------\n\n"
        f"You can use the above User ID (or Email) and Password to log in to {config.APP_NAME}.\n"
        f"Please keep these credentials safe.\n\n"
        f"Thank you for using {config.APP_NAME}.\n\n"
        f"Regards,\n{config.APP_NAME} Team"
    )
    return send_email(to_email, subject, body)


def send_admin_registration_email(full_name: str, mobile: str, email: str, user_id: str) -> bool:
    """Notification email sent to the administrator whenever a new citizen registers."""
    subject = f"[{config.APP_NAME}] New User Registration - {full_name}"
    body = (
        f"A new user has registered on {config.APP_NAME}.\n\n"
        f"Name        : {full_name}\n"
        f"Citizen ID  : {user_id}\n"
        f"Mobile      : {mobile}\n"
        f"Email       : {email}\n\n"
        f"Registration completed successfully."
    )
    return send_email(config.ADMIN_EMAIL, subject, body)


# ---------------------------------------------------------------------------
# OFFICER ACCOUNT CREATION EMAIL (sent by the Admin Dashboard)
# ---------------------------------------------------------------------------
def send_officer_welcome_email(to_email: str, full_name: str, officer_id: str,
                                username: str, temp_password: str, department: str) -> bool:
    """
    Welcome email sent to a newly onboarded Officer, right after an
    Administrator creates their account from the Admin Dashboard.
    Includes the Officer Name, Officer ID, Username, Temporary Password,
    Department and login instructions, as both a plain-text fallback and
    a professional HTML template.

    Returns True/False exactly like send_email() - it never raises, so a
    delivery failure here never rolls back the officer account that was
    already created in the database.
    """
    subject = f"Welcome to {config.APP_NAME}"

    body = (
        f"Welcome {full_name}\n\n"
        f"Your {config.APP_NAME} officer account has been created.\n\n"
        f"Officer ID        : {officer_id}\n"
        f"Username          : {username}\n"
        f"Temporary Password: {temp_password}\n"
        f"Department        : {department}\n\n"
        f"Please login and change your password after your first login.\n\n"
        f"Regards,\n{config.APP_NAME} Administration"
    )

    html_body = f"""\
<html>
  <body style="margin:0;padding:0;background-color:#F3F4F6;font-family:Segoe UI,Arial,sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
           style="background-color:#F3F4F6;padding:32px 0;">
      <tr>
        <td align="center">
          <table role="presentation" width="480" cellpadding="0" cellspacing="0"
                 style="background-color:#FFFFFF;border-radius:12px;overflow:hidden;
                        box-shadow:0 2px 10px rgba(0,0,0,0.06);">
            <tr>
              <td style="background:linear-gradient(135deg,#2563EB,#38BDF8);
                         padding:28px 32px;text-align:center;">
                <h1 style="margin:0;color:#FFFFFF;font-size:22px;">{config.APP_NAME}</h1>
                <p style="margin:6px 0 0;color:#E0F2FE;font-size:13px;">
                  Officer Account Notification
                </p>
              </td>
            </tr>
            <tr>
              <td style="padding:28px 32px 8px;">
                <p style="margin:0 0 4px;font-size:16px;color:#111827;">
                  Welcome, <strong>{full_name}</strong>
                </p>
                <p style="margin:0 0 20px;font-size:14px;color:#4B5563;">
                  Your {config.APP_NAME} officer account has been created by an
                  administrator. Your login details are below.
                </p>
              </td>
            </tr>
            <tr>
              <td style="padding:0 32px;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
                       style="background-color:#F9FAFC;border:1px solid #E7E9F0;
                              border-radius:10px;">
                  <tr>
                    <td style="padding:14px 18px;font-size:13px;color:#6B7280;
                               border-bottom:1px solid #E7E9F0;">Officer Name</td>
                    <td style="padding:14px 18px;font-size:13px;color:#111827;
                               font-weight:600;border-bottom:1px solid #E7E9F0;"
                        align="right">{full_name}</td>
                  </tr>
                  <tr>
                    <td style="padding:14px 18px;font-size:13px;color:#6B7280;
                               border-bottom:1px solid #E7E9F0;">Officer ID</td>
                    <td style="padding:14px 18px;font-size:13px;color:#111827;
                               font-weight:600;border-bottom:1px solid #E7E9F0;"
                        align="right">{officer_id}</td>
                  </tr>
                  <tr>
                    <td style="padding:14px 18px;font-size:13px;color:#6B7280;
                               border-bottom:1px solid #E7E9F0;">Username</td>
                    <td style="padding:14px 18px;font-size:13px;color:#111827;
                               font-weight:600;border-bottom:1px solid #E7E9F0;"
                        align="right">{username}</td>
                  </tr>
                  <tr>
                    <td style="padding:14px 18px;font-size:13px;color:#6B7280;
                               border-bottom:1px solid #E7E9F0;">Temporary Password</td>
                    <td style="padding:14px 18px;font-size:13px;color:#DC2626;
                               font-weight:700;border-bottom:1px solid #E7E9F0;"
                        align="right">{temp_password}</td>
                  </tr>
                  <tr>
                    <td style="padding:14px 18px;font-size:13px;color:#6B7280;">Department</td>
                    <td style="padding:14px 18px;font-size:13px;color:#111827;
                               font-weight:600;" align="right">{department}</td>
                  </tr>
                </table>
              </td>
            </tr>
            <tr>
              <td style="padding:20px 32px 8px;">
                <p style="margin:0;font-size:13px;color:#4B5563;line-height:1.6;">
                  Please log in to {config.APP_NAME} using the Officer ID (or the
                  Username above) together with your temporary password, and
                  change your password immediately after your first login.
                </p>
              </td>
            </tr>
            <tr>
              <td style="padding:20px 32px 28px;">
                <p style="margin:0;font-size:13px;color:#111827;">Regards,</p>
                <p style="margin:2px 0 0;font-size:13px;color:#111827;font-weight:600;">
                  {config.APP_NAME} Administration
                </p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
"""

    return send_email(to_email, subject, body, html_body=html_body)


# ---------------------------------------------------------------------------
# SHARED ADMIN NOTIFICATION BUILDER
# ---------------------------------------------------------------------------
def send_admin_notification_email(kind: str, full_name: str, user_id: str, details: dict,
                                    submitted_at: str = None, attachments: list = None,
                                    reference_id: str = None) -> bool:
    """
    Single reusable notification email builder for the Admin, shared by
    both the Complaint and Suggestion modules so neither one duplicates
    email-building/attachment logic.

    `kind` is a short label such as "Complaint" or "Suggestion" (used in
    the subject line and body wording). `details` is an ordered dict of
    extra label -> value lines specific to that submission type (category,
    severity, department, suggestion type, etc.) rendered under the
    common Citizen Name / Citizen ID / Date & Time header every admin
    notification must include. `attachments` is the list of file paths (if
    any) the citizen uploaded - unsupported or missing files are silently
    skipped rather than failing the whole email (see `_collect_attachments`).
    """
    if not submitted_at:
        from datetime import datetime
        submitted_at = datetime.now().strftime("%d-%b-%Y %I:%M %p")

    subject = f"[{config.APP_NAME}] New {kind} Filed" + (f" - {reference_id}" if reference_id else "")

    lines = [
        f"A new {kind.lower()} has been submitted on {config.APP_NAME}.",
        "",
        f"Citizen Name : {full_name}",
        f"Citizen ID   : {user_id}",
        f"Date & Time  : {submitted_at}",
        "",
    ]
    for label, value in (details or {}).items():
        if value not in (None, ""):
            lines.append(f"{label} : {value}")

    valid_attachments = _collect_attachments(*(attachments or []))
    if valid_attachments:
        lines.append("")
        lines.append(f"Attachments ({len(valid_attachments)}):")
        for a in valid_attachments:
            lines.append(f"  - {os.path.basename(a)}")

    lines.append("")
    lines.append(f"Please review this {kind.lower()} in the Admin Dashboard.")

    body = "\n".join(lines)
    return send_email(config.ADMIN_EMAIL, subject, body, attachments=valid_attachments)


# ---------------------------------------------------------------------------
# COMPLAINT SUBMISSION EMAILS
# ---------------------------------------------------------------------------
def send_complaint_confirmation_email(to_email: str, full_name: str, complaint_id: str, category: str) -> bool:
    """Confirmation email sent to the citizen right after filing a complaint."""
    subject = f"Complaint Registered - {complaint_id}"
    body = (
        f"Dear {full_name},\n\n"
        f"Your complaint has been registered successfully.\n"
        f"Complaint ID : {complaint_id}\n"
        f"Category     : {category}\n"
        f"Status       : Received\n\n"
        f"You can track the status of your complaint anytime from your Citizen Dashboard.\n\n"
        f"Regards,\n{config.APP_NAME} Team"
    )
    return send_email(to_email, subject, body)


def send_admin_complaint_notification_email(full_name: str, complaint) -> bool:
    """
    Detailed notification email sent to the administrator every time a
    citizen submits a new complaint. `complaint` is the Complaint object
    returned by Complaint.file_new(). Any files the citizen uploaded with
    the complaint (image/video/PDF/document) are automatically attached -
    built on the shared send_admin_notification_email() helper so this
    stays in sync with the Suggestion module instead of duplicating email
    logic.
    """
    details = {
        "Complaint ID": complaint.complaint_id,
        "Category": complaint.category,
        "Full Address": getattr(complaint, "full_address", "") or "-",
        "Landmark": getattr(complaint, "landmark", None),
        "Pincode": getattr(complaint, "pincode", None),
        "AI Generated Title": complaint.ai_title,
        "AI Summary": complaint.ai_summary,
        "Severity": complaint.severity,
        "Priority": complaint.priority,
        "Responsible Dept.": complaint.department,
        "AI Trust Check": complaint.fake_check_label,
    }
    attachments = [
        getattr(complaint, "image_path", None),
        getattr(complaint, "video_path", None),
        getattr(complaint, "pdf_path", None),
        getattr(complaint, "document_path", None),
    ]
    return send_admin_notification_email(
        "Complaint", full_name, complaint.user_id, details,
        attachments=attachments, reference_id=complaint.complaint_id,
    )


# ---------------------------------------------------------------------------
# SUGGESTION EMAILS
# ---------------------------------------------------------------------------
def send_admin_suggestion_notification_email(full_name: str, user_id: str, suggestion_message: str,
                                               submitted_at: str = None, attachments: list = None) -> bool:
    """
    Notification email sent to the administrator every time a citizen submits
    a new suggestion. Built on the shared send_admin_notification_email()
    helper so it stays in sync with the Complaint module instead of
    duplicating email logic - never raises, so a delivery failure here
    never affects the suggestion that was already saved in the database.
    `attachments` lets the citizen's uploaded file(s) (e.g. a supporting
    photo) be attached the same way complaint attachments are.
    """
    details = {"Suggestion Message": suggestion_message}
    return send_admin_notification_email(
        "Suggestion", full_name, user_id, details,
        submitted_at=submitted_at, attachments=attachments,
    )


# ---------------------------------------------------------------------------
# COMPLAINT STATUS EMAILS
# ---------------------------------------------------------------------------
def send_status_update_email(to_email: str, full_name: str, complaint_id: str, new_status: str) -> bool:
    """Generic status-change email (used for statuses without a dedicated template below)."""
    subject = f"Complaint Status Updated - {complaint_id}"
    body = (
        f"Dear {full_name},\n\n"
        f"The status of your complaint {complaint_id} has been updated to: {new_status}\n\n"
        f"Regards,\n{config.APP_NAME} Team"
    )
    return send_email(to_email, subject, body)


def send_in_progress_email(to_email: str, full_name: str, complaint_id: str) -> bool:
    """Sent to the citizen when their complaint status changes to 'In Progress'."""
    subject = f"Your Complaint is Now In Progress - {complaint_id}"
    body = (
        f"Dear {full_name},\n\n"
        f"Good news! Work has started on your complaint.\n"
        f"Complaint ID : {complaint_id}\n"
        f"Status       : In Progress\n\n"
        f"We will notify you again once the work is completed.\n\n"
        f"Regards,\n{config.APP_NAME} Team"
    )
    return send_email(to_email, subject, body)


def send_completion_review_email(to_email: str, full_name: str, complaint_id: str) -> bool:
    """Sent to the citizen when their complaint is marked 'Completed', asking for feedback."""
    subject = f"Complaint Completed - Please Share Your Feedback ({complaint_id})"
    body = (
        f"Dear {full_name},\n\n"
        f"Your complaint {complaint_id} has been marked as Completed.\n\n"
        f"Please login to {config.APP_NAME} and review the completed work - "
        f"your feedback helps us improve our services.\n\n"
        f"Regards,\n{config.APP_NAME} Team"
    )
    return send_email(to_email, subject, body)
