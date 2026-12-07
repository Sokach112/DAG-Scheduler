"""Optional SMTP delivery for invitations and password resets."""

import smtplib
from email.message import EmailMessage
from typing import Optional

from . import config


def send_email(to: str, subject: str, body: str) -> bool:
    if not config.SMTP_HOST or not to:
        return False
    message = EmailMessage()
    message["From"] = config.SMTP_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as smtp:
            if config.SMTP_STARTTLS:
                smtp.starttls()
            if config.SMTP_USERNAME:
                smtp.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
            smtp.send_message(message)
        return True
    except Exception:
        return False


def send_invitation(to: str, link: str, inviter: str,
                    expires_at: str) -> bool:
    return send_email(
        to,
        "You are invited to DAG Scheduler",
        f"{inviter} invited you to DAG Scheduler.\n\n"
        f"Accept the invitation: {link}\n\n"
        f"This link expires at {expires_at}.\n",
    )


def send_password_reset(to: str, link: str, expires_at: str) -> bool:
    return send_email(
        to,
        "Reset your DAG Scheduler password",
        f"Reset your password using this link:\n\n{link}\n\n"
        f"This link expires at {expires_at}.\n"
        "If you did not request this, you can ignore this email.\n",
    )
