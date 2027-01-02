"""Creating and changing images.

By default the free Pollinations service is used. It needs no key but cannot change an
existing image. With ANU_IMAGE_MODEL set, a paid OpenRouter model is used for both.
"""

import base64
import logging
import re
from typing import Literal
from urllib.parse import quote

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from anu.core.db import File, new_id
from anu.core.limits import rate_limit
from anu.services.files import FileError, detect

log = logging.getLogger(__name__)
FREE_URL = "https://image.pollinations.ai/prompt/"
SHAPES = {
    "square": ("1:1", 1024, 1024),
    "wide": ("16:9", 1280, 720),
    "tall": ("9:16", 720, 1280),
}
PER_HOUR = 20
TIMEOUT = 120
MAX_BYTES = 20 * 1024**2


class ImageError(Exception):
    """Safe to show to the user."""


class ImageArgs(BaseModel):
    prompt: str = Field(
        min_length=3,
        max_length=1500,
        description="In English: subject, setting, style, light and any text to show",
    )
    shape: Literal["square", "wide", "tall"] = "square"
    change_last: bool = Field(
        False,
        description="True to change the newest image in this chat instead of making a "
        "new one. The prompt then says what to change.",
    )


def file_name(prompt: str, mime: str) -> str:
    words = re.findall(r"\w+", prompt)[:6]
    return f"{' '.join(words)[:60] or 'image'}.{mime.split('/')[1]}"


async def newest_file(ctx) -> File | None:
    async with ctx.services.db.read() as s:
        return await s.scalar(
            select(File)
            .where(File.conversation_id == ctx.conversation_id, File.kind == "image")
            .order_by(File.created_at.desc())
            .limit(1)
        )


async def newest_image(ctx) -> str:
    file = await newest_file(ctx)
    uri = file and await ctx.services.files.data_uri(file.id, file.mime)
    if not uri:
        raise ImageError("There is no image in this chat to change.")
    return uri


async def _free(http, prompt: str, shape: str) -> bytes:
    _, width, height = SHAPES[shape]
    reply = await http.get(
        FREE_URL + quote(prompt, safe=""),
        params={
            "width": width,
            "height": height,
            "seed": int(new_id()[:7], 16),  # otherwise "try again" repeats itself
            "nologo": "true",
            "private": "true",
            "safe": "true",
        },
    )
    reply.raise_for_status()
    return reply.content


async def _paid(http, settings, prompt: str, shape: str, source: str) -> bytes:
    body = {"model": settings.anu_image_model, "prompt": prompt}
    if source:
        body["input_references"] = [{"type": "image_url", "image_url": {"url": source}}]
    else:
        body["aspect_ratio"] = SHAPES[shape][0]
    reply = await http.post(
        f"{settings.llm_base_url}/images",
        headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
        json=body,
    )
    if reply.status_code == 402:
        raise ImageError("Your OpenRouter account has no credit for images.")
    reply.raise_for_status()
    return base64.b64decode(reply.json()["data"][0]["b64_json"])


async def draw(ctx, prompt: str, shape: str, change_last: bool = False) -> File:
    """Makes a picture and saves it in this chat."""
    settings = ctx.services.settings
    try:
        await rate_limit(ctx.services.cache, "images", ctx.user.id, PER_HOUR, 3600)
    except HTTPException:
        raise ImageError(f"You can create {PER_HOUR} images an hour. Try again later.")
    source = await newest_image(ctx) if change_last else ""
    transport = httpx.AsyncHTTPTransport(retries=2)  # only failed connections
    try:
        async with httpx.AsyncClient(
            timeout=TIMEOUT, transport=transport, follow_redirects=True
        ) as http:
            if settings.anu_image_model:
                data = await _paid(http, settings, prompt, shape, source)
            else:
                data = await _free(http, prompt, shape)
        kind, mime = detect("", data)
        if kind != "image" or len(data) > MAX_BYTES:
            raise ImageError("The image service sent something that is not an image.")
        return await ctx.services.files.save(
            ctx.user.id,
            file_name(prompt, mime),
            data,
            ctx.conversation_id,
            chunks=[],
        )
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        log.warning("Image service answered %s", status)
        if status == 429:
            raise ImageError("The image service is busy. Try again in a minute.")
        if status in (400, 403, 451):
            raise ImageError("The image service refused this description.")
        raise ImageError("The image service is not working right now.")
    except httpx.TimeoutException:
        raise ImageError("The image took too long. Please try again.")
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        # The text of the error can hold the prompt, so only its type is logged.
        log.warning("Image request failed: %s", type(exc).__name__)
        raise ImageError("The image service cannot be reached right now.")
    except FileError as exc:
        full = "storage" in str(exc)
        raise ImageError(str(exc) if full else "The image service sent a broken image.")


async def create_image(ctx, a: ImageArgs) -> str:
    if a.change_last and not ctx.services.settings.anu_image_model:
        raise ImageError(
            "The free image service cannot change an existing image. Describe the "
            "whole picture to get a new one."
        )
    file = await draw(ctx, a.prompt, a.shape, a.change_last)
    ctx.card({"type": "image", "file": file.id, "name": file.name, "prompt": a.prompt})
    return "The image is ready and the user can see it. Do not link to it."
