from __future__ import annotations

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Iterable

from .config import get_secret


def smtp_configured() -> bool:
    required = ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD"]
    return all(get_secret(k) for k in required)


def smtp_debug_info() -> dict:
    """
    비밀번호는 절대 노출하지 않고 SMTP 설정 상태만 확인합니다.
    """
    password = get_secret("SMTP_PASSWORD")
    return {
        "SMTP_HOST": get_secret("SMTP_HOST") or "(없음)",
        "SMTP_PORT": get_secret("SMTP_PORT") or "(없음)",
        "SMTP_USER": get_secret("SMTP_USER") or "(없음)",
        "SMTP_PASSWORD_SET": "yes" if password else "no",
        "SMTP_PASSWORD_LENGTH": len(password) if password else 0,
    }


def humanize_smtp_error(exc: Exception) -> str:
    """
    Streamlit Cloud에서 원본 에러가 redacted 되어도 사용자가 원인을 알 수 있게
    안전한 설명으로 변환합니다.
    """
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return (
            "SMTP 인증 실패입니다. Gmail을 쓰는 경우 일반 로그인 비밀번호가 아니라 "
            "Google 계정의 2단계 인증을 켠 뒤 발급받은 '앱 비밀번호' 16자리를 "
            "SMTP_PASSWORD에 넣어야 합니다. 앱 비밀번호의 공백은 제거해도 됩니다. "
            "또한 SMTP_USER는 발신 Gmail 주소 전체와 정확히 같아야 합니다."
        )

    if isinstance(exc, smtplib.SMTPConnectError):
        return "SMTP 서버 연결에 실패했습니다. SMTP_HOST, SMTP_PORT, 네트워크 정책을 확인하세요."

    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return "SMTP 서버 연결이 중간에 끊겼습니다. 포트/TLS 설정 또는 서버 제한을 확인하세요."

    if isinstance(exc, TimeoutError):
        return "SMTP 연결 시간이 초과되었습니다. SMTP_HOST/PORT 또는 방화벽/클라우드 네트워크 제한을 확인하세요."

    return f"SMTP 오류: {type(exc).__name__}: {exc}"


def send_newsletter(
    recipients: Iterable[str],
    subject: str,
    html_body: str,
    text_body: str = "",
) -> tuple[int, list[str]]:
    host = get_secret("SMTP_HOST")
    port_raw = get_secret("SMTP_PORT", "587")
    user = get_secret("SMTP_USER")
    password = get_secret("SMTP_PASSWORD")
    from_name = get_secret("SMTP_FROM_NAME", "My News Agent")

    if not all([host, port_raw, user, password]):
        return 0, ["SMTP 설정이 없습니다. .env 또는 Streamlit Secrets의 SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD를 확인하세요."]

    try:
        port = int(port_raw)
    except ValueError:
        return 0, [f"SMTP_PORT 값이 숫자가 아닙니다: {port_raw}"]

    sent = 0
    errors: list[str] = []

    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=30)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
    except Exception as exc:
        return 0, [humanize_smtp_error(exc)]

    try:
        with server:
            if port != 465:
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
                    errors.append(f"{to_addr}: {humanize_smtp_error(exc)}")

    except Exception as exc:
        return sent, [humanize_smtp_error(exc)]

    return sent, errors
