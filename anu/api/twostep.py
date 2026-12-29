"""Two-step sign-in: a code from an authenticator app besides the password."""

import io
import json

import segno
from cryptography.fernet import InvalidToken
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, update

from anu.api.auth import confirm_password, record
from anu.api.deps import Me, Svc, router
from anu.core import totp
from anu.core.db import User
from anu.core.limits import rate_limit
from anu.core.security import hash_token
from anu.services.providers import cipher

SETUP_SECONDS = 900


class Confirm(BaseModel):
    password: str = Field("", max_length=200)


@router.post("/me/two-step/start")
async def start(body: Confirm, request: Request, user: Me, svc: Svc):
    """A secret to scan. Nothing is saved until a code proves the app has it."""
    await confirm_password(svc, user, body.password, request)
    if user.totp:
        raise HTTPException(400, "Two-step sign-in is already on.")
    secret = totp.new_secret()
    picture = io.BytesIO()
    segno.make(totp.address(secret, user.email), error="m").save(
        picture, kind="svg", omitsize=True, border=2, dark="#000", light="#fff"
    )
    sealed = json.dumps({"user": user.id, "secret": secret}).encode()
    return {
        "qr": picture.getvalue().decode(),
        "secret": secret,
        "token": cipher(svc.settings).encrypt(sealed).decode(),
    }


class TurnOn(BaseModel):
    token: str = Field(max_length=1000)
    code: str = Field(max_length=20)


@router.post("/me/two-step")
async def turn_on(body: TurnOn, request: Request, user: Me, svc: Svc):
    await rate_limit(svc.cache, "two-step", user.id, 10, 600)
    box = cipher(svc.settings)
    try:
        sealed = json.loads(box.decrypt(body.token.encode(), ttl=SETUP_SECONDS))
    except (InvalidToken, ValueError):
        raise HTTPException(400, "This took too long. Please start again.")
    if sealed["user"] != user.id:
        raise HTTPException(400, "Please start again.")
    counter = totp.match(sealed["secret"], body.code)
    if counter is None:
        raise HTTPException(400, "That code is wrong. Try the newest one.")
    codes = totp.recovery_codes()
    async with svc.db.write() as s:
        await s.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                totp=box.encrypt(sealed["secret"].encode()).decode(),
                totp_used=counter,
                recovery=[hash_token(c) for c in codes],
            )
        )
    await record(svc, user.id, "two_step_on", request)
    return {"codes": codes}


@router.post("/me/two-step/off")
async def turn_off(body: Confirm, request: Request, user: Me, svc: Svc):
    await confirm_password(svc, user, body.password, request)
    async with svc.db.write() as s:
        await s.execute(
            update(User)
            .where(User.id == user.id)
            .values(totp=None, totp_used=None, recovery=None)
        )
    await record(svc, user.id, "two_step_off", request)
    return {"ok": True}


async def passes(svc, user: User, code: str) -> bool:
    """Whether a code is right. Each one, app or recovery, works once."""
    try:
        secret = cipher(svc.settings).decrypt(user.totp.encode()).decode()
        counter = totp.match(secret, code, user.totp_used or 0)
    except InvalidToken:  # the server's key changed; recovery codes still work
        counter = None
    async with svc.db.write() as s:
        if counter is not None:
            used = await s.execute(
                update(User)
                .where(
                    User.id == user.id,
                    or_(User.totp_used.is_(None), User.totp_used < counter),
                )
                .values(totp_used=counter)
            )
            return used.rowcount == 1
        row = await s.get(User, user.id, with_for_update=True)
        hashed = hash_token(code.strip().lower())
        if hashed not in (row.recovery or []):
            return False
        row.recovery = [c for c in row.recovery if c != hashed]
        return True
