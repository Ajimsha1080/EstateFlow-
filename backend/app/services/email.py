"""SMTP email. Without SMTP configuration, emails are recorded as 'simulated' and never reported as sent."""
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)


def smtp_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_from)


def send_email(to: str, subject: str, body: str) -> dict:
    """Returns {"status": "sent"|"simulated"|"failed", "detail": str}."""
    s = get_settings()
    if not to:
        return {"status": "failed", "detail": "No recipient address"}
    if not smtp_configured():
        return {"status": "simulated", "detail": f"SMTP not configured — email to {to} recorded, not sent"}
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_use_tls:
                smtp.starttls()
            if s.smtp_username and s.smtp_password:
                smtp.login(s.smtp_username, s.smtp_password)
            smtp.send_message(msg)
        return {"status": "sent", "detail": f"Email sent to {to}"}
    except Exception as exc:
        log.warning("SMTP send failed: %s", type(exc).__name__)
        return {"status": "failed", "detail": f"SMTP error: {type(exc).__name__}"}
