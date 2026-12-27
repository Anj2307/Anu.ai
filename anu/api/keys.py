"""Adding, choosing and removing the user's own model keys."""

from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from anu.api.deps import Me, Svc, router
from anu.core.db import ApiKey, Audit
from anu.core.limits import rate_limit
from anu.services import providers

Name = Literal["openai", "anthropic", "gemini", "openrouter"]


class KeyBody(BaseModel):
    key: str = Field(min_length=10, max_length=300, pattern=r"^\s*[\x21-\x7e]+\s*$")


class ModelBody(BaseModel):
    model: str = Field(min_length=1, max_length=120)


@router.get("/keys")
async def list_keys(user: Me, svc: Svc):
    saved = {r.provider: r for r in await providers.rows(svc.db, user.id)}
    out = []
    for name, provider in providers.PROVIDERS.items():
        row = saved.get(name)
        out.append(
            {
                "provider": name,
                "label": provider.label,
                "keys_page": provider.keys_page,
                "hint": row.hint if row else "",
                "model": row.model if row else "",
                "models": row.models if row else [],
            }
        )
    return out


async def own_key(s, user_id: str, name: str) -> ApiKey | None:
    where = (ApiKey.user_id == user_id, ApiKey.provider == name)
    return await s.scalar(select(ApiKey).where(*where))


@router.put("/keys/{name}")
async def save_key(name: Name, body: KeyBody, user: Me, svc: Svc):
    await rate_limit(svc.cache, "keys", user.id, 10, 600)
    key = body.key.strip()
    try:
        models = await providers.fetch_models(name, key)
    except providers.ProviderError as exc:
        raise HTTPException(400, str(exc))
    secret = providers.cipher(svc.settings).encrypt(key.encode()).decode()
    async with svc.db.write() as s:
        row = await own_key(s, user.id, name)
        if row is None:
            row = ApiKey(user_id=user.id, provider=name, model="")
            s.add(row)
        row.secret, row.hint, row.models = secret, key[-4:], models
        if row.model not in models:
            row.model = providers.first_choice(name, models)
        s.add(Audit(user_id=user.id, action="key_added", data={}))
        model = row.model
    return {"model": f"{name}:{model}"}


@router.patch("/keys/{name}")
async def choose_model(name: Name, body: ModelBody, user: Me, svc: Svc):
    async with svc.db.write() as s:
        row = await own_key(s, user.id, name)
        if row is None or body.model not in row.models:
            raise HTTPException(404, "That model is not in your list.")
        row.model = body.model
    return {"model": f"{name}:{body.model}"}


@router.delete("/keys/{name}")
async def remove_key(name: Name, user: Me, svc: Svc):
    async with svc.db.write() as s:
        await s.execute(
            delete(ApiKey).where(ApiKey.user_id == user.id, ApiKey.provider == name)
        )
        s.add(Audit(user_id=user.id, action="key_removed", data={}))
    return {"ok": True}
