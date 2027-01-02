"""Downloads as PDF, Word or Excel, and page previews."""

import asyncio
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import Form, HTTPException, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from anu.api.deps import Me, Svc, log, router
from anu.core.db import File
from anu.core.limits import rate_limit
from anu.services import documents, slides

# A preview may run its own scripts, but cannot reach Anu, its cookie or the internet.
PREVIEW_CSP = (
    "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; img-src data: blob:; frame-ancestors 'self'"
)


class ExportBody(BaseModel):
    title: str = Field("document", max_length=200)
    content: str = Field(min_length=1, max_length=documents.MAX_CHARS)
    format: Literal["pdf", "docx", "xlsx"]


@router.post("/export")
async def export(body: ExportBody, user: Me, svc: Svc):
    await rate_limit(svc.cache, "export", user.id, 30)
    make = documents.MAKE[body.format]
    try:
        data = await asyncio.to_thread(make, body.title, body.content)
    except Exception as exc:
        log.warning("Could not make a %s file: %r", body.format, exc)
        raise HTTPException(422, "This could not be turned into that kind of file.")
    return attachment(data, body.title, body.format, documents.TYPES[body.format])


def attachment(data: bytes, title: str, ending: str, kind: str) -> Response:
    name = quote(documents.file_name(title, ending))
    return Response(
        data,
        media_type=kind,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )


class SlidesBody(slides.Deck):
    file: str = Field("", max_length=64)


@router.post("/slides")
async def powerpoint(body: SlidesBody, user: Me, svc: Svc):
    """The presentation as a PowerPoint file, with the changes the user made."""
    await rate_limit(svc.cache, "export", user.id, 30)
    photo = None
    if body.file:
        async with svc.db.read() as s:
            file = await s.get(File, body.file)
        path = svc.files.path(body.file)
        # A deleted photo is no reason to refuse the slides.
        if file and file.user_id == user.id and file.kind == "image" and path.exists():
            photo = await asyncio.to_thread(path.read_bytes)
    try:
        data = await asyncio.to_thread(slides.to_pptx, body, photo)
    except Exception as exc:
        log.warning("Could not make a PowerPoint file: %r", exc)
        raise HTTPException(422, "These slides could not be made into a file.")
    return attachment(data, body.title, "pptx", slides.TYPE)


@router.post("/preview")
async def preview(user: Me, html: Annotated[str, Form(max_length=200_000)]):
    return HTMLResponse(html, headers={"Content-Security-Policy": PREVIEW_CSP})
