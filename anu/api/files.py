"""Uploaded files."""

from typing import Annotated

from fastapi import Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select

from anu.api.deps import Me, Svc, check_project, file_dict, own_chat, router
from anu.core.db import File
from anu.core.limits import rate_limit
from anu.services.files import FileError


@router.post("/files")
async def upload(
    file: UploadFile,
    user: Me,
    svc: Svc,
    chat_id: Annotated[str, Form()] = "",
    project_id: Annotated[str, Form()] = "",
):
    """Add a file to a chat, else to a project, else to the knowledge base."""
    await rate_limit(svc.cache, "upload", user.id, 30)
    if (file.size or 0) > svc.settings.max_upload_mb * 1024**2:
        raise HTTPException(413, f"Files can be up to {svc.settings.max_upload_mb} MB.")
    if chat_id:
        project_id = ""
    async with svc.db.read() as s:
        if chat_id:
            await own_chat(s, user, chat_id)
        await check_project(s, user, project_id)
    try:
        saved = await svc.files.save(
            user.id,
            file.filename or "file",
            await file.read(),
            chat_id or None,
            project_id or None,
        )
    except FileError as exc:
        raise HTTPException(400, str(exc))
    return file_dict(saved)


@router.get("/files")
async def knowledge_files(user: Me, svc: Svc):
    async with svc.db.read() as s:
        rows = await s.scalars(
            select(File)
            .where(
                File.user_id == user.id,
                File.conversation_id.is_(None),
                File.project_id.is_(None),
            )
            .order_by(File.created_at.desc())
        )
        return [file_dict(f) for f in rows]


@router.get("/files/{file_id}")
async def download(file_id: str, user: Me, svc: Svc):
    async with svc.db.read() as s:
        file = await s.get(File, file_id)
    path = svc.files.path(file_id)
    if file is None or file.user_id != user.id or not path.exists():
        raise HTTPException(404, "File not found.")
    return FileResponse(
        path,
        media_type=file.mime,
        filename=file.name,
        content_disposition_type="inline" if file.kind == "image" else "attachment",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.delete("/files/{file_id}")
async def delete_file(file_id: str, user: Me, svc: Svc):
    try:
        await svc.files.delete(user.id, file_id)
    except FileError as exc:
        raise HTTPException(404, str(exc))
    return {"ok": True}
