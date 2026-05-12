from __future__ import annotations

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Iterable

from .config import get_secret


def smtp_configured() -> bool:
    required = ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD"]
    return all(get_secret(k) for k in required)


def send_newsletter(
    recipients: Iterable[str],
    subject: str,
    html_body: str,
    text_body: str = "",
) -> tuple[int, list[str]]:
    host = get_secret("SMTP_HOST")
    port = int(get_secret("SMTP_PORT", "587"))
    user = get_secret("SMTP_USER")
    password = get_secret("SMTP_PASSWORD")
    from_name = get_secret("SMTP_FROM_NAME", "My News Agent")

    if not all([host, port, user, password]):
        return 0, ["SMTP 설정이 없습니다. .env 또는 Streamlit Secrets를 확인하세요."]

    sent = 0
    errors: list[str] = []

    with smtplib.SMTP(host, port, timeout=30) as server:
        server.starttls()
        server.login(user, password)

        for to_addr in recipients:
            to_addr = str(to_addr).strip()
            if not to_addr:
                continue

            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{from_name} <{user}>"
            msg["To"] = to_addr

            if text_body:
                msg.attach(MIMEText(text_body, "plain", "utf-8"))
            msg.attach(MIMEText(html_body, "html", "utf-8"))

            try:
                server.sendmail(user, [to_addr], msg.as_string())
                sent += 1
            except Exception as exc:
                errors.append(f"{to_addr}: {exc}")

    return sent, errors
