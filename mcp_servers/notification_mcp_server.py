"""Notification MCP Server (lokal, stdio).

Iki katmanli, insan-onayli bildirim:
  - draft_*  : TASLAK uretir, GONDERMEZ (orkestrator otomatik bunlari cagirir).
  - send_email: insan ONAYINDAN sonra GERCEK SMTP ile gonderir (config.SMTP_*).

Boylece "side-effect yok" kurali korunur: otomatik akis hicbir sey gondermez,
yalnizca operator onaylayinca gercek gonderim olur. Uretimde SMTP_HOST kurumsal
relay'e ayarlanir; bos ise send_email "yapilandirilmadi" doner (akis kirilmaz).

Araclar:
  - draft_email(to, subject, body)   -> e-posta TASLAGI
  - draft_slack(channel, body)        -> Slack mesaji TASLAGI
  - send_email(to, subject, body, approver?) -> GERCEK gonderim (onay sonrasi)

Bildirim ajani draft_* araclarini, backend onay endpoint'i send_email'i cagirir.
"""
from __future__ import annotations

import smtplib
import sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

import config  # noqa: E402

mcp = FastMCP("notification")


@mcp.tool()
def draft_email(to: str, subject: str, body: str) -> dict:
    """E-posta TASLAGI hazirlar. GONDERMEZ — onizleme doner.

    Gercek gonderim icin smtplib kullanilabilir ama bu server bilinerek
    gondermez; status her zaman 'draft_only'.
    """
    return {
        "channel": "email",
        "status": "draft_only",      # ASLA gonderilmez
        "sent": False,
        "to": to,
        "subject": subject,
        "body": body,
        "note": "TASLAK. Gercek gonderim yapilmadi (insan onayi gerekir).",
    }


@mcp.tool()
def draft_slack(channel: str, body: str) -> dict:
    """Slack mesaji TASLAGI hazirlar. GONDERMEZ — onizleme doner."""
    return {
        "channel": "slack",
        "status": "draft_only",
        "sent": False,
        "slack_channel": channel,
        "body": body,
        "note": "TASLAK. Gercek gonderim yapilmadi (insan onayi gerekir).",
    }


@mcp.tool()
def send_email(to: str, subject: str, body: str, approver: str = "operator") -> dict:
    """E-postayi GERCEKTEN gonderir (insan onayindan sonra cagrilir).

    SMTP ayarlari config.SMTP_* (ortam degiskenlerinden) okunur. SMTP_HOST bos ise
    gonderim YAPILMAZ ve status='not_configured' doner — akis kirilmaz, operatore
    yapilandirma eksigi bildirilir. Gonderilen her mail outputs/sent_emails/ altina
    .eml olarak da arsivlenir (denetim izi).
    """
    recipient = config.SMTP_TO_OVERRIDE or to

    if not config.SMTP_HOST:
        return {
            "channel": "email",
            "status": "not_configured",
            "sent": False,
            "to": recipient,
            "subject": subject,
            "note": "SMTP yapilandirilmadi (SMTP_HOST bos). Gercek gonderim icin "
                    "SMTP_HOST/PORT/USER/PASS ortam degiskenlerini ayarlayin.",
        }

    msg = EmailMessage()
    msg["From"] = config.SMTP_FROM
    msg["To"] = recipient
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="fabrika.local")
    msg["X-Approved-By"] = approver
    msg.set_content(body)

    try:
        if config.SMTP_PORT == 465:
            server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=20)
        else:
            server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20)
        with server:
            server.ehlo()
            if config.SMTP_USE_TLS and config.SMTP_PORT != 465:
                server.starttls()
                server.ehlo()
            if config.SMTP_USER:
                server.login(config.SMTP_USER, config.SMTP_PASS)
            server.send_message(msg)
    except Exception as exc:  # SMTP/ag hatasi — akisi kirma, hatayi raporla
        return {
            "channel": "email",
            "status": "error",
            "sent": False,
            "to": recipient,
            "subject": subject,
            "error": f"{type(exc).__name__}: {exc}",
            "note": "Gercek gonderim denendi ama SMTP hatasi olustu.",
        }

    # Denetim izi: gonderileni .eml olarak arsivle (Message-ID bazli ad)
    safe_id = msg["Message-ID"].strip("<>").replace("@", "_at_").replace("/", "_")
    eml_path = config.SENT_EMAILS_DIR / f"{safe_id}.eml"
    try:
        eml_path.write_bytes(bytes(msg))
    except OSError:
        eml_path = None

    return {
        "channel": "email",
        "status": "sent",
        "sent": True,
        "to": recipient,
        "subject": subject,
        "body": body,
        "message_id": msg["Message-ID"],
        "approved_by": approver,
        "archived_eml": str(eml_path) if eml_path else None,
        "note": f"E-posta {recipient} adresine GONDERILDI ({approver} onayiyla).",
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
