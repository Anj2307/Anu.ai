"""A user's own OpenAI, Anthropic, Gemini or OpenRouter key.

Keys are stored encrypted, are only ever sent to their own provider, and are never
given back to the browser. The addresses are fixed here, so a key cannot be pointed
at another server.
"""

import logging
import os
import re
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from anu.core.db import ApiKey

log = logging.getLogger(__name__)


class ProviderError(Exception):
    """Safe to show to the user."""


@dataclass(frozen=True)
class Provider:
    label: str
    base_url: str  # speaks the OpenAI chat format
    check_url: str  # refuses a wrong key
    keys_page: str
    chat: str  # which of its models can chat
    prefer: str  # the first choice: capable without being the dearest


PROVIDERS = {
    "openai": Provider(
        "OpenAI",
        "https://api.openai.com/v1",
        "https://api.openai.com/v1/models",
        "https://platform.openai.com/api-keys",
        r"^(gpt|o\d|chatgpt)",
        r"^gpt-[\d.]+-mini$",
    ),
    "anthropic": Provider(
        "Anthropic",
        "https://api.anthropic.com/v1/",
        "https://api.anthropic.com/v1/models?limit=100",
        "https://console.anthropic.com/settings/keys",
        r"^claude",
        r"sonnet",
    ),
    "gemini": Provider(
        "Google Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "https://generativelanguage.googleapis.com/v1beta/openai/models",
        "https://aistudio.google.com/apikey",
        r"^gemini",
        r"^gemini-[\d.]+-flash$",
    ),
    "openrouter": Provider(
        "OpenRouter",
        "https://openrouter.ai/api/v1",
        "https://openrouter.ai/api/v1/key",  # its model list needs no key
        "https://openrouter.ai/keys",
        r".",
        r"^openrouter/auto$",
    ),
}
NOT_CHAT = re.compile(
    r"embed|audio|realtime|tts|whisper|image|transcribe|moderation|search|instruct|"
    r"live|vision-preview|computer-use|codex|sora|dall"
)

# For the run that is going on: the user's keys, and the model of theirs they chose.
KEYS: ContextVar[dict] = ContextVar("provider_keys", default={})
CHOSEN: ContextVar[str] = ContextVar("chosen_model", default="")
# Where to tell the user that Anu's own model had to answer instead of theirs.
NOTICE: ContextVar = ContextVar("model_notice", default=None)
# A list that collects which models answered, as fallbacks and routers may choose.
USED: ContextVar[list | None] = ContextVar("models_used", default=None)


def split(model: str) -> tuple[str, str]:
    """("openai", "gpt-x") for a user's model, else ("", model)."""
    name, _, rest = (model or "").partition(":")
    return (name, rest) if name in PROVIDERS and rest else ("", model)


def usable(model: str | None) -> str:
    return model if model and split(model)[0] in KEYS.get() else ""


def cipher(settings) -> Fernet:
    if settings.anu_secret_key:
        return Fernet(settings.anu_secret_key.encode())
    path = Path(settings.data_dir) / "secret.key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(handle, "wb") as file:
                file.write(Fernet.generate_key())
        except FileExistsError:
            pass
    return Fernet(path.read_bytes().strip())


def _headers(name: str, key: str) -> dict:
    if name == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {key}"}


def _newest_first(model: str):
    return [int(n) for n in re.findall(r"\d+", model)]


async def fetch_models(name: str, key: str) -> list[str]:
    """Checks the key and lists what it can chat with."""
    provider = PROVIDERS[name]
    try:
        async with httpx.AsyncClient(timeout=20) as http:
            reply = await http.get(provider.check_url, headers=_headers(name, key))
            if reply.status_code in (400, 401, 403):
                raise ProviderError(f"{provider.label} refused that key.")
            reply.raise_for_status()
            if name == "openrouter":
                reply = await http.get(f"{provider.base_url}/models")
                reply.raise_for_status()
            found = [m["id"].removeprefix("models/") for m in reply.json()["data"]]
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        log.warning("Could not check a %s key: %s", name, type(exc).__name__)
        raise ProviderError(f"{provider.label} could not be reached. Try again.")
    chat = [
        m
        for m in found
        if re.search(provider.chat, m)
        and (name == "openrouter" or not NOT_CHAT.search(m))
    ]
    if name == "openrouter":
        chat = ["openrouter/auto", *sorted(set(chat) - {"openrouter/auto"})]
    elif name != "anthropic":  # Anthropic already lists the newest first
        chat.sort(key=_newest_first, reverse=True)
    if not chat:
        raise ProviderError(f"This {provider.label} key has no chat models.")
    return chat[:400]


def first_choice(name: str, models: list[str]) -> str:
    prefer = PROVIDERS[name].prefer
    return next((m for m in models if re.search(prefer, m)), models[0])


async def rows(db, user_id: str) -> list[ApiKey]:
    async with db.read() as s:
        found = await s.scalars(select(ApiKey).where(ApiKey.user_id == user_id))
        return list(found)


async def keys_of(services, user_id: str) -> dict:
    out = {}
    for row in await rows(services.db, user_id):
        try:
            plain = cipher(services.settings).decrypt(row.secret.encode()).decode()
        except (InvalidToken, ValueError):
            log.warning("A saved %s key can no longer be read", row.provider)
            continue
        out[row.provider] = plain
    return out


async def chosen_models(db, user_id: str) -> list[dict]:
    """For the model menu: the one picked for each connected provider."""
    return [
        {
            "id": f"{row.provider}:{row.model}",
            "label": f"{PROVIDERS[row.provider].label}: {row.model}",
        }
        for row in await rows(db, user_id)
        if row.provider in PROVIDERS
    ]
