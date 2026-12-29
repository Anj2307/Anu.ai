"""Six-digit codes from an authenticator app (RFC 6238), and recovery codes."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP = 30  # seconds a code lasts


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret: str, counter: int) -> str:
    key = base64.b32decode(secret)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    at = digest[-1] & 15
    number = struct.unpack(">I", digest[at : at + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06}"


def match(secret: str, code: str, after: int = 0) -> int | None:
    """The counter of a right code. One step either way allows for a slow clock,
    and only counters after the last used one, so no code works twice."""
    code = "".join(code.split())
    current = int(time.time() // STEP)
    for counter in (current, current - 1, current + 1):
        if counter > after and hmac.compare_digest(
            code_at(secret, counter).encode(), code.encode()
        ):
            return counter
    return None


def address(secret: str, email: str) -> str:
    """What the QR code holds."""
    return f"otpauth://totp/Anu:{quote(email)}?secret={secret}&issuer=Anu"


def recovery_codes() -> list[str]:
    letters = "abcdefghjkmnpqrstuvwxyz23456789"  # none that look alike
    return [
        "-".join("".join(secrets.choice(letters) for _ in range(5)) for _ in range(2))
        for _ in range(8)
    ]
