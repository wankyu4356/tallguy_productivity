"""Tell people how the run went: a Teams/Slack webhook and/or e-mail.

A notification that cannot be sent is itself reported (the caller writes an
alert file next to the outputs), because the worst unattended failure is the
one nobody hears about.
"""
from __future__ import annotations

import json
import smtplib
import urllib.request
from email.message import EmailMessage
from pathlib import Path

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

HTTP_TIMEOUT = 20


def configured() -> list[str]:
    out = []
    if settings.NOTIFY_WEBHOOK_URL:
        out.append("webhook")
    if settings.SMTP_HOST and settings.MAIL_TO:
        out.append("mail")
    return out


def _webhook_payload(url: str, subject: str, body: str) -> dict:
    """Slack and classic Teams connectors take {"text"}; Teams Workflows
    (Power Automate) webhooks take a message with an Adaptive Card."""
    host = url.split("/")[2].lower() if "://" in url else ""
    if "logic.azure.com" in host or "powerplatform.com" in host or "powerautomate" in host:
        return {"type": "message", "attachments": [{
            "contentType": "application/vnd.microsoft.card.adaptive",
            "content": {"type": "AdaptiveCard", "version": "1.4",
                        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                        "body": [{"type": "TextBlock", "text": subject, "weight": "Bolder",
                                  "size": "Medium", "wrap": True},
                                 {"type": "TextBlock", "text": body, "wrap": True}]}}]}
    return {"text": f"*{subject}*\n{body}"}


def _send_webhook(subject: str, body: str) -> None:
    url = settings.NOTIFY_WEBHOOK_URL
    data = json.dumps(_webhook_payload(url, subject, body)).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        if resp.status >= 300:
            raise OSError(f"HTTP {resp.status}")


def _send_mail(subject: str, body: str, attachments: list[Path]) -> None:
    to = [a.strip() for a in settings.MAIL_TO.replace(";", ",").split(",") if a.strip()]
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.MAIL_FROM or settings.SMTP_USER
    msg["To"] = ", ".join(to)
    limit = settings.MAIL_ATTACH_MAX_MB * 1024 * 1024
    skipped = []
    for path in attachments:
        if path.exists() and path.stat().st_size <= limit:
            sub = "pdf" if path.suffix.lower() == ".pdf" else "octet-stream"
            msg.add_attachment(path.read_bytes(), maintype="application", subtype=sub,
                               filename=path.name)
        elif path.exists():
            skipped.append(path.name)
    if skipped:
        body += ("\n\n※ 용량이 커서 첨부하지 않은 파일: " + ", ".join(skipped)
                 + " — 전달 폴더에서 확인해 주세요.")
    msg.set_content(body)
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=HTTP_TIMEOUT) as smtp:
        if settings.SMTP_STARTTLS:
            smtp.starttls()
        if settings.SMTP_USER:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.send_message(msg, to_addrs=to)


def send(subject: str, body: str, attachments: list[Path] | None = None) -> dict:
    """Send on every configured channel. Returns {channel: "ok" | error text}."""
    results: dict[str, str] = {}
    for channel in configured():
        try:
            if channel == "webhook":
                _send_webhook(subject, body)
            else:
                _send_mail(subject, body, attachments or [])
            results[channel] = "ok"
        except Exception as e:
            results[channel] = f"{type(e).__name__}: {str(e)[:160]}"
            logger.error(f"[알림] {channel} 전송 실패 | {results[channel]}")
    if not results:
        logger.info("[알림] 설정된 알림 채널이 없습니다 (NOTIFY_WEBHOOK_URL / SMTP_HOST+MAIL_TO)")
    return results


def any_ok(results: dict) -> bool:
    return any(v == "ok" for v in results.values())
