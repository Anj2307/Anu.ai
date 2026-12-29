"""Passwords, tokens and HTTP hardening."""

import asyncio
import base64
import hashlib
import hmac
import secrets
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}
# Hashing is deliberately expensive, so only a few may run at once.
_hashing = asyncio.Semaphore(4)

CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src 'self' data: blob: https://serpapi.com https://*.gstatic.com; "
    "font-src 'self'; manifest-src 'self'; base-uri 'none'; "
    "form-action 'self'; frame-src 'self'; frame-ancestors 'none'"
)


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)


async def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    async with _hashing:
        digest = await asyncio.to_thread(_scrypt, password, salt)
    return base64.b64encode(salt + digest).decode()


async def verify_password(password: str, stored: str | None) -> bool:
    """Does the same work for unknown accounts, so timing does not reveal them."""
    raw = base64.b64decode(stored) if stored else bytes(80)
    async with _hashing:
        digest = await asyncio.to_thread(_scrypt, password, raw[:16])
    return hmac.compare_digest(digest, raw[16:]) and stored is not None


def new_token(prefix: str = "") -> str:
    return prefix + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Only hashes are stored, so a leaked database contains no usable tokens."""
    return hashlib.sha256(token.encode()).hexdigest()


class SecurityMiddleware:
    """Same-origin check for writes, a body size cap and security headers."""

    def __init__(self, app, max_body: int):
        self.app = app
        self.max_body = max_body

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        headers = Headers(scope=scope)

        async def send_secured(message):
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                out.setdefault("Content-Security-Policy", CSP)  # previews set their own
                out["X-Content-Type-Options"] = "nosniff"
                out["Referrer-Policy"] = "same-origin"
                # Other sites get no handle on this window and cannot embed its data.
                out["Cross-Origin-Opener-Policy"] = "same-origin"
                out["Cross-Origin-Resource-Policy"] = "same-origin"
                out["Permissions-Policy"] = "microphone=(self), camera=(self)"
                # Without a rule, browsers keep an old script after an update.
                private = scope["path"].startswith("/api/")
                out.setdefault("Cache-Control", "no-store" if private else "no-cache")
            await send(message)

        if scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            origin = headers.get("origin")
            if origin and urlsplit(origin).netloc != headers.get("host"):
                response = JSONResponse({"detail": "Cross-site request refused"}, 403)
                return await response(scope, receive, send_secured)
            # Requiring a length lets the cap be enforced before reading anything.
            length = headers.get("content-length", "")
            if "transfer-encoding" in headers or (length and not length.isdigit()):
                response = JSONResponse({"detail": "Content-Length required"}, 411)
                return await response(scope, receive, send_secured)
            if int(length or 0) > self.max_body:
                response = JSONResponse({"detail": "Request is too large"}, 413)
                return await response(scope, receive, send_secured)

        await self.app(scope, receive, send_secured)
