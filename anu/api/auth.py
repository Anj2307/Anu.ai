"""Accounts, sign-in and the profile."""

import re
from typing import Literal

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from anu.agent.styles import STYLES
from anu.api.admin import is_admin
from anu.api.deps import COOKIE, Me, Svc, client_ip, router
from anu.core.db import Audit, File, Session, User, now
from anu.core.limits import rate_limit
from anu.core.security import hash_password, hash_token, new_token, verify_password
from anu.services import providers
from anu.services.signin import google_ready

SHOWN = (
    "signed_in",
    "sign_in_failed",
    "password_changed",
    "password_reset",
    "google_connected",
    "two_step_on",
    "two_step_off",
    "data_downloaded",
    "suspended",
    "restored",
    "others_signed_out",
    "flight_booked",
    "key_added",
    "key_removed",
)


SUSPENDED = "This account is suspended. Please contact the owner of this Anu."


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)
    name: str = Field("", max_length=80)


class Login(Credentials):
    code: str = Field("", max_length=20)


def clean_email(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise HTTPException(400, "Enter a valid email address.")
    return value


# The first ones anyone guessing would try.
COMMON = set(
    "password password1 password123 passw0rd 12345678 123456789 1234567890 "
    "qwerty123 qwertyuiop 11111111 00000000 iloveyou admin123 welcome1 "
    "welcome123 abc12345 india123".split()
)


def check_new_password(password: str, email: str):
    if len(password) < 8:
        raise HTTPException(400, "Use a password of at least 8 characters.")
    if password.lower() in COMMON or password.lower() in (email, email.split("@")[0]):
        raise HTTPException(400, "That password is too easy to guess.")


async def record(svc, user_id: str, action: str, request: Request | None = None):
    """Kept so people can see what happened to their account."""
    data = {"ip": client_ip(request)} if request else {}
    async with svc.db.write() as s:
        s.add(Audit(user_id=user_id, action=action, data=data))


async def sign_in(svc, response: Response, user_id: str):
    token, seconds = new_token(), svc.settings.session_days * 86400
    async with svc.db.write() as s:
        if (await s.get(User, user_id)).suspended:
            raise HTTPException(403, SUSPENDED)
        s.add(
            Session(
                token_hash=hash_token(token),
                user_id=user_id,
                expires_at=now() + seconds,
            )
        )
    response.set_cookie(
        COOKIE,
        token,
        max_age=seconds,
        httponly=True,
        samesite="lax",
        secure=svc.settings.anu_cookie_secure,
    )


@router.post("/signup")
async def signup(body: Credentials, request: Request, response: Response, svc: Svc):
    if not svc.settings.anu_allow_signup:
        raise HTTPException(403, "New accounts are closed.")
    await rate_limit(svc.cache, "signup", client_ip(request), 10, 3600)
    email = clean_email(body.email)
    check_new_password(body.password, email)
    user = User(
        email=email,
        password_hash=await hash_password(body.password),
        name=body.name.strip(),
    )
    try:
        async with svc.db.write() as s:
            s.add(user)
    except IntegrityError:
        raise HTTPException(409, "This email already has an account. Sign in instead.")
    await sign_in(svc, response, user.id)
    return {"ok": True}


@router.post("/login")
async def login(body: Login, request: Request, response: Response, svc: Svc):
    email = body.email.strip().lower()
    from anu.api.twostep import passes  # it needs this module first

    await rate_limit(svc.cache, "login-ip", client_ip(request), 30, 600)
    await rate_limit(svc.cache, "login", hash_token(email), 10, 600)
    async with svc.db.read() as s:
        user = await s.scalar(select(User).where(User.email == email))
    if not await verify_password(body.password, user.password_hash if user else None):
        if user:
            await record(svc, user.id, "sign_in_failed", request)
        raise HTTPException(401, "The email or password is wrong.")
    if user.totp:
        if not body.code:
            return {"ok": False, "second_step": True}
        if not await passes(svc, user, body.code):
            await record(svc, user.id, "sign_in_failed", request)
            raise HTTPException(401, "That code is wrong or was already used.")
    await sign_in(svc, response, user.id)
    await record(svc, user.id, "signed_in", request)
    return {"ok": True}


@router.post("/logout")
async def logout(request: Request, response: Response, svc: Svc):
    async with svc.db.write() as s:
        token = hash_token(request.cookies.get(COOKIE, ""))
        await s.execute(delete(Session).where(Session.token_hash == token))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
async def me(user: Me, svc: Svc):
    return {
        "email": user.email,
        "admin": await is_admin(svc, user),
        "name": user.name,
        "instructions": user.instructions,
        "style": user.style or "",
        "auto_memory": user.auto_memory is not False,
        "two_step": bool(user.totp),
        "recovery_left": len(user.recovery or []),
        "shield": user.shield is not False,
        "has_password": bool(user.password_hash),
        "google": bool(user.google_sub),
        "google_ready": google_ready(svc.settings),
        "models": svc.settings.models,
        "own_models": await providers.chosen_models(svc.db, user.id),
        "web_search": bool(svc.settings.tavily_api_key or svc.settings.serpapi_api_key),
        "images": svc.settings.anu_image_model != "off",
        "image_editing": svc.settings.anu_image_model not in ("", "off"),
        "live_prices": bool(svc.settings.serpapi_api_key),
        "model_ready": bool(
            svc.settings.openrouter_api_key or await providers.rows(svc.db, user.id)
        ),
        "max_upload_mb": svc.settings.max_upload_mb,
    }


class Profile(BaseModel):
    name: str | None = Field(None, max_length=80)
    instructions: str | None = Field(None, max_length=3000)
    style: Literal["", *STYLES] | None = None
    auto_memory: bool | None = None
    shield: bool | None = None


@router.patch("/me")
async def update_me(body: Profile, user: Me, svc: Svc):
    values = body.model_dump(exclude_none=True)
    if values:
        async with svc.db.write() as s:
            await s.execute(update(User).where(User.id == user.id).values(**values))
    return {"ok": True}


class PasswordChange(BaseModel):
    current: str = Field("", max_length=200)
    new: str = Field(max_length=200)


FRESH_SECONDS = 600


async def confirm_password(svc, user: User, password: str, request: Request):
    """Before anything that cannot be undone: is this really the account's owner?"""
    await rate_limit(svc.cache, "password", user.id, 10, 600)
    if user.password_hash:
        if not await verify_password(password, user.password_hash):
            raise HTTPException(403, "The current password is wrong.")
        return
    # A Google account has no password, so it must have just signed in.
    token = hash_token(request.cookies.get(COOKIE, ""))
    async with svc.db.read() as s:
        session = await s.get(Session, token)
    started = session.expires_at - svc.settings.session_days * 86400 if session else 0
    if now() - started > FRESH_SECONDS:
        raise HTTPException(403, "Sign out, sign in with Google again, then retry.")


@router.post("/me/password")
async def change_password(
    body: PasswordChange, request: Request, response: Response, user: Me, svc: Svc
):
    await confirm_password(svc, user, body.current, request)
    check_new_password(body.new, user.email)
    hashed = await hash_password(body.new)
    async with svc.db.write() as s:
        await s.execute(
            update(User).where(User.id == user.id).values(password_hash=hashed)
        )
        # Signs out every other device.
        await s.execute(delete(Session).where(Session.user_id == user.id))
    await sign_in(svc, response, user.id)
    await record(svc, user.id, "password_changed")
    return {"ok": True}


@router.get("/me/security")
async def security(user: Me, svc: Svc):
    async with svc.db.read() as s:
        devices = await s.scalar(
            select(func.count())
            .select_from(Session)
            .where(Session.user_id == user.id, Session.expires_at > now())
        )
        rows = await s.scalars(
            select(Audit)
            .where(Audit.user_id == user.id, Audit.action.in_(SHOWN))
            .order_by(Audit.created_at.desc())
            .limit(15)
        )
        events = [
            {"action": e.action, "at": e.created_at, "ip": e.data.get("ip", "")}
            for e in rows
        ]
    return {"devices": devices, "events": events}


@router.post("/me/sign-out-others")
async def sign_out_others(request: Request, user: Me, svc: Svc):
    mine = hash_token(request.cookies.get(COOKIE, ""))
    async with svc.db.write() as s:
        await s.execute(
            delete(Session).where(
                Session.user_id == user.id, Session.token_hash != mine
            )
        )
    await record(svc, user.id, "others_signed_out")
    return {"ok": True}


class PasswordOnly(BaseModel):
    password: str = Field("", max_length=200)


@router.post("/me/delete")
async def delete_account(
    body: PasswordOnly, request: Request, response: Response, user: Me, svc: Svc
):
    await confirm_password(svc, user, body.password, request)
    async with svc.db.write() as s:
        files = list(await s.scalars(select(File.id).where(File.user_id == user.id)))
        await s.execute(delete(User).where(User.id == user.id))
    svc.files.unlink(files)
    response.delete_cookie(COOKIE)
    return {"ok": True}
