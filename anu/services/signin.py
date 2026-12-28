"""Google sign-in and the mail for a forgotten password."""

import asyncio
import base64
import hashlib
import json
import logging
import smtplib
import ssl
import sys
import time
from email.message import EmailMessage
from urllib.parse import urlencode, urlsplit

import httpx

log = logging.getLogger(__name__)

GOOGLE_PAGE = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
RESET_MINUTES = 30


def google_ready(settings) -> bool:
    return bool(settings.google_client_id and settings.google_client_secret)


def on_this_computer(settings) -> bool:
    host = urlsplit(settings.anu_public_url).hostname
    return host in ("127.0.0.1", "localhost", "::1")


def reset_way(settings) -> str:
    """How a reset link reaches someone: "mail", "console" or "" for not at all."""
    if settings.smtp_host:
        return "mail"
    # Only the person at this computer can see its console.
    return "console" if on_this_computer(settings) else ""


def public(settings, path: str) -> str:
    """Links are built from the set address, never from what a request claims."""
    return settings.anu_public_url.rstrip("/") + path


def callback_url(settings) -> str:
    return public(settings, "/api/auth/google/callback")


def google_url(settings, state: str, verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    query = {
        "client_id": settings.google_client_id,
        "redirect_uri": callback_url(settings),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{GOOGLE_PAGE}?{urlencode(query)}"


def claims(token: str, client_id: str) -> dict:
    """Who an ID token is about. It must come straight from Google over TLS, which
    is why its signature needs no second check (OpenID Connect, section 3.1.3.7).
    """
    body = token.split(".")[1]
    found = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    if (
        found.get("iss") not in ISSUERS
        or found.get("aud") != client_id
        or found.get("exp", 0) < time.time()
        or found.get("email_verified") not in (True, "true")
        or not found.get("sub")
        or not found.get("email")
    ):
        raise ValueError("Google did not confirm this account.")
    return found


async def google_account(settings, code: str, verifier: str) -> dict:
    async with httpx.AsyncClient(timeout=15) as client:
        reply = await client.post(
            GOOGLE_TOKEN,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": callback_url(settings),
                "grant_type": "authorization_code",
                "code_verifier": verifier,
            },
        )
    reply.raise_for_status()
    return claims(reply.json()["id_token"], settings.google_client_id)


def _mail(settings, to: str, subject: str, text: str):
    message = EmailMessage()
    message["From"] = settings.mail_from or settings.smtp_user
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    context = ssl.create_default_context()
    host, port = settings.smtp_host, settings.smtp_port
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=20, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
    with server:
        if port != 465:
            server.starttls(context=context)  # never send the password unencrypted
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)


async def send_reset(settings, to: str, link: str):
    text = (
        "Someone, hopefully you, asked to reset the password of your Anu account.\n\n"
        f"Choose a new one here within {RESET_MINUTES} minutes:\n{link}\n\n"
        "If it was not you, ignore this mail. Your password has not changed."
    )
    if reset_way(settings) == "console":
        # print, not log: the link must not be kept in any log or the admin page.
        print(f"\nPassword reset link for {to}:\n{link}\n", file=sys.stderr, flush=True)
        return
    try:
        await asyncio.to_thread(_mail, settings, to, "Reset your Anu password", text)
    except (OSError, smtplib.SMTPException) as error:
        log.warning("The reset mail could not be sent: %s", type(error).__name__)
