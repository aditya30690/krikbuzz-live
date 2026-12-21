"""Outgoing email over SMTP (stdlib only). Used for password reset links.

Delivery is real or it is reported as unavailable: when SMTP is not configured the caller
gets a clear 503 instead of a pretend "email sent".
"""

from __future__ import annotations

import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from app.config import Settings


def configured(s: Settings) -> bool:
    return bool(s.smtp_host and s.mail_from)


def _send(s: Settings, to: str, subject: str, text: str, html: str) -> None:
    msg = EmailMessage()
    msg["From"] = s.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    ctx = ssl.create_default_context()  # certificate + hostname verified
    if s.smtp_ssl:
        with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, context=ctx, timeout=15) as smtp:
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.starttls(context=ctx)  # never send credentials or links in plaintext
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)


async def send(s: Settings, to: str, subject: str, text: str, html: str) -> None:
    await asyncio.to_thread(_send, s, to, subject, text, html)
