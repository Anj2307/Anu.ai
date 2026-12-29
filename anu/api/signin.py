"""Signing in with Google, and getting back in after forgetting a password."""

import logging
import secrets

from fastapi import BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from anu.api.auth import check_new_password, clean_email, record, sign_in
from anu.api.deps import Svc, client_ip, current_user, router
from anu.core.db import PasswordReset, Session, User, now
from anu.core.limits import rate_limit
from anu.core.security import hash_password, hash_token, new_token
from anu.services import signin

log = logging.getLogger(__name__)

STATE = "anu_google"


@router.get("/auth/options")
async def options(svc: Svc):
    return {
        "google": signin.google_ready(svc.settings),
        "reset": signin.reset_way(svc.settings),
        "signup": svc.settings.anu_allow_signup,
    }


@router.get("/auth/google")
async def google_start(request: Request, svc: Svc, connect: bool = False):
    if not signin.google_ready(svc.settings):
        raise HTTPException(404, "Google sign-in is not set up.")
    await rate_limit(svc.cache, "google", client_ip(request), 20, 600)
    # The cookie below only returns on the address Google sends people back to.
    home = signin.public(svc.settings, "")
    if request.headers.get("host") != home.split("//")[-1].split("/")[0]:
        if connect:  # the sign-in here is not known at the other address
            return back("google=address")
        return RedirectResponse(f"{home}/api/auth/google", 303)
    state, verifier = new_token(), new_token()
    reply = RedirectResponse(signin.google_url(svc.settings, state, verifier), 303)
    reply.set_cookie(
        STATE,
        f"{state}.{verifier}.{int(connect)}",
        max_age=600,
        path="/api/auth",
        httponly=True,
        samesite="lax",
        secure=svc.settings.anu_cookie_secure,
    )
    return reply


def back(where: str) -> RedirectResponse:
    reply = RedirectResponse(f"/#{where}", 303)
    reply.delete_cookie(STATE, path="/api/auth")
    return reply


@router.get("/auth/google/callback")
async def google_callback(
    request: Request, svc: Svc, code: str = "", state: str = "", error: str = ""
):
    if not signin.google_ready(svc.settings):
        raise HTTPException(404, "Google sign-in is not set up.")
    kept = request.cookies.get(STATE, "").split(".")
    # Without this, someone could sign a visitor in to an account of their choosing.
    if error or not code or len(kept) != 3:
        return back("signin=cancelled")
    if not secrets.compare_digest(state.encode(), kept[0].encode()):
        return back("signin=failed")
    try:
        who = await signin.google_account(svc.settings, code, kept[1])
        email = clean_email(who["email"])
    except Exception as problem:  # refused code, no network, odd reply
        log.warning("Google sign-in failed: %s", type(problem).__name__)
        return back("signin=failed")
    if kept[2] == "1":
        return await connect_google(request, svc, who["sub"], email)

    async with svc.db.read() as s:
        user = await s.scalar(select(User).where(User.google_sub == who["sub"]))
        if user is None and await s.scalar(select(User).where(User.email == email)):
            # The address alone does not prove who made that account here.
            return back("signin=exists")
    if user is not None and user.suspended:
        return back("signin=suspended")
    if user is None:
        if not svc.settings.anu_allow_signup:
            return back("signin=closed")
        user = User(
            email=email,
            password_hash="",
            google_sub=who["sub"],
            name=str(who.get("name", ""))[:80],
        )
        try:
            async with svc.db.write() as s:
                s.add(user)
        except IntegrityError:
            return back("signin=failed")
    reply = back("")
    await sign_in(svc, reply, user.id)
    await record(svc, user.id, "signed_in", request)
    return reply


async def connect_google(request: Request, svc, sub: str, email: str):
    try:
        user = await current_user(request, svc)
    except HTTPException:
        return back("signin=failed")
    if email != user.email:
        return back("google=mismatch")
    async with svc.db.write() as s:
        await s.execute(update(User).where(User.id == user.id).values(google_sub=sub))
    await record(svc, user.id, "google_connected", request)
    return back("google=connected")


class Forgot(BaseModel):
    email: str = Field(max_length=254)


async def make_link(svc, email: str):
    async with svc.db.read() as s:
        user = await s.scalar(select(User).where(User.email == email))
    if user is None:
        return
    token = new_token()
    async with svc.db.write() as s:
        await s.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))
        s.add(
            PasswordReset(
                token_hash=hash_token(token),
                user_id=user.id,
                expires_at=now() + signin.RESET_MINUTES * 60,
            )
        )
    link = signin.public(svc.settings, f"/#reset={token}")
    await signin.send_reset(svc.settings, user.email, link)


@router.post("/password/forgot")
async def forgot(body: Forgot, request: Request, later: BackgroundTasks, svc: Svc):
    if not signin.reset_way(svc.settings):
        raise HTTPException(404, "Password reset is not set up on this server.")
    email = clean_email(body.email)
    await rate_limit(svc.cache, "forgot-ip", client_ip(request), 10, 3600)
    await rate_limit(svc.cache, "forgot", hash_token(email), 3, 3600)
    # Done after replying, so neither the answer nor its timing shows who exists.
    later.add_task(make_link, svc, email)
    return {"ok": True}


class Reset(BaseModel):
    token: str = Field(max_length=100)
    new: str = Field(max_length=200)


@router.post("/password/reset")
async def reset(body: Reset, request: Request, response: Response, svc: Svc):
    await rate_limit(svc.cache, "reset", client_ip(request), 10, 600)
    hashed_token = hash_token(body.token)
    async with svc.db.read() as s:
        user = await s.scalar(
            select(User)
            .join(PasswordReset, PasswordReset.user_id == User.id)
            .where(
                PasswordReset.token_hash == hashed_token,
                PasswordReset.expires_at > now(),
            )
        )
    expired = HTTPException(400, "This link has expired. Ask for a new one.")
    if user is None:
        raise expired
    check_new_password(body.new, user.email)
    hashed = await hash_password(body.new)
    async with svc.db.write() as s:
        used = await s.execute(
            delete(PasswordReset).where(PasswordReset.token_hash == hashed_token)
        )
        if used.rowcount != 1:  # the same link, twice at once
            raise expired
        await s.execute(
            update(User).where(User.id == user.id).values(password_hash=hashed)
        )
        await s.execute(delete(Session).where(Session.user_id == user.id))
    await record(svc, user.id, "password_reset", request)
    if user.totp:  # a mailbox alone must not open an account with two steps
        return {"ok": True, "sign_in": True}
    await sign_in(svc, response, user.id)
    return {"ok": True}
