"""Projects, the file library, saved prompts and branching chats."""

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update

from anu.api.deps import Me, Svc, chat_dict, file_dict, own_chat
from anu.core.db import Conversation, File, Message, Project, Prompt, User, now
from anu.core.limits import rate_limit
from anu.services.files import FileError

router = APIRouter(prefix="/api")
MAX_PROJECTS = 100
MAX_PROMPTS = 200


# ---- projects ----


class ProjectBody(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    instructions: str = Field("", max_length=5000)


def project_dict(p: Project) -> dict:
    keys = ("id", "name", "instructions", "updated_at")
    return {k: getattr(p, k) for k in keys}


async def own_project(s, user: User, project_id: str) -> Project:
    project = await s.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise HTTPException(404, "Project not found.")
    return project


@router.get("/projects")
async def list_projects(user: Me, svc: Svc):
    async with svc.db.read() as s:
        rows = await s.scalars(
            select(Project)
            .where(Project.user_id == user.id)
            .order_by(Project.updated_at.desc())
        )
        return [project_dict(p) for p in rows]


@router.post("/projects")
async def create_project(body: ProjectBody, user: Me, svc: Svc):
    async with svc.db.write() as s:
        count = await s.scalar(
            select(func.count()).select_from(Project).where(Project.user_id == user.id)
        )
        if count >= MAX_PROJECTS:
            raise HTTPException(400, f"There can be at most {MAX_PROJECTS} projects.")
        project = Project(
            user_id=user.id, name=body.name.strip(), instructions=body.instructions
        )
        s.add(project)
        await s.flush()
        return project_dict(project)


@router.get("/projects/{project_id}")
async def get_project(project_id: str, user: Me, svc: Svc):
    async with svc.db.read() as s:
        project = await own_project(s, user, project_id)
        files = await s.scalars(
            select(File)
            .where(File.project_id == project_id)
            .order_by(File.created_at.desc())
        )
        return {**project_dict(project), "files": [file_dict(f) for f in files]}


@router.put("/projects/{project_id}")
async def update_project(project_id: str, body: ProjectBody, user: Me, svc: Svc):
    async with svc.db.write() as s:
        project = await own_project(s, user, project_id)
        project.name, project.instructions = body.name.strip(), body.instructions
        project.updated_at = now()
        return project_dict(project)


@router.delete("/projects/{project_id}")
async def delete_project(project_id: str, user: Me, svc: Svc):
    """Remove the project and its files. Its chats move to the normal list."""
    async with svc.db.write() as s:
        project = await own_project(s, user, project_id)
        files = list(
            await s.scalars(select(File.id).where(File.project_id == project_id))
        )
        await s.execute(delete(File).where(File.project_id == project_id))
        await s.execute(
            update(Conversation)
            .where(Conversation.project_id == project_id)
            .values(project_id=None)
        )
        await s.delete(project)
    svc.files.unlink(files)
    return {"ok": True}


# ---- library ----


@router.get("/library")
async def library(user: Me, svc: Svc, q: str = "", kind: str = ""):
    """Every file the user has, wherever it was uploaded."""
    query = (
        select(File, Conversation.title, Project.name)
        .outerjoin(Conversation, Conversation.id == File.conversation_id)
        .outerjoin(Project, Project.id == File.project_id)
        .where(File.user_id == user.id)
        .order_by(File.created_at.desc())
        .limit(200)
    )
    if q := q.strip()[:100]:
        query = query.where(File.name.icontains(q, autoescape=True))
    if kind in ("image", "document"):
        query = query.where(File.kind == kind)
    async with svc.db.read() as s:
        rows = await s.execute(query)
        used = await s.scalar(
            select(func.sum(File.size)).where(File.user_id == user.id)
        )
        return {
            "files": [
                {
                    **file_dict(f),
                    "chat_id": f.conversation_id,
                    "place": chat or project or "Knowledge base",
                }
                for f, chat, project in rows
            ],
            "used": used or 0,
            "limit": svc.files.quota,
        }


class CopyBody(BaseModel):
    chat_id: str


@router.post("/files/{file_id}/copy")
async def copy_file(file_id: str, body: CopyBody, user: Me, svc: Svc):
    """Use a library file in a chat. A copy, so deleting either is safe."""
    await rate_limit(svc.cache, "upload", user.id, 30)
    async with svc.db.read() as s:
        await own_chat(s, user, body.chat_id)
    try:
        return file_dict(await svc.files.copy(user.id, file_id, body.chat_id))
    except FileError as exc:
        raise HTTPException(400, str(exc))


# ---- saved prompts ----


class PromptBody(BaseModel):
    title: str = Field("", max_length=80)
    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")


@router.get("/prompts")
async def list_prompts(user: Me, svc: Svc):
    async with svc.db.read() as s:
        rows = await s.scalars(
            select(Prompt)
            .where(Prompt.user_id == user.id)
            .order_by(Prompt.created_at.desc())
        )
        return [{"id": p.id, "title": p.title, "text": p.text} for p in rows]


@router.post("/prompts")
async def create_prompt(body: PromptBody, user: Me, svc: Svc):
    title = body.title.strip() or re.sub(r"\s+", " ", body.text).strip()[:50]
    async with svc.db.write() as s:
        count = await s.scalar(
            select(func.count()).select_from(Prompt).where(Prompt.user_id == user.id)
        )
        if count >= MAX_PROMPTS:
            raise HTTPException(400, f"There can be at most {MAX_PROMPTS} prompts.")
        prompt = Prompt(user_id=user.id, title=title, text=body.text.strip())
        s.add(prompt)
        await s.flush()
        return {"id": prompt.id}


@router.delete("/prompts/{prompt_id}")
async def delete_prompt(prompt_id: str, user: Me, svc: Svc):
    async with svc.db.write() as s:
        prompt = await s.get(Prompt, prompt_id)
        if prompt is None or prompt.user_id != user.id:
            raise HTTPException(404, "Prompt not found.")
        await s.delete(prompt)
    return {"ok": True}


# ---- branching ----


class BranchBody(BaseModel):
    message_id: str


def images(m: Message) -> list[dict]:
    """Pictures Anu made, and posts with a photo."""
    return [c for c in m.meta.get("cards", []) if c.get("file")]


@router.post("/chats/{chat_id}/branch")
async def branch_chat(chat_id: str, body: BranchBody, user: Me, svc: Svc):
    """Copy a chat up to one message, to try another direction from there."""
    await rate_limit(svc.cache, "branch", user.id, 20)
    async with svc.db.read() as s:
        chat = await own_chat(s, user, chat_id)
        last = await s.get(Message, body.message_id)
        if last is None or last.conversation_id != chat_id:
            raise HTTPException(404, "Message not found.")
        messages = list(
            await s.scalars(
                select(Message)
                .where(Message.conversation_id == chat_id, Message.seq <= last.seq)
                .order_by(Message.seq)
            )
        )
    keep_summary = chat.summary_upto <= last.seq
    async with svc.db.write() as s:
        branch = Conversation(
            user_id=user.id,
            project_id=chat.project_id,
            title=f"{chat.title[:100]} (branch)",
            tainted=chat.tainted,
            summary=chat.summary if keep_summary else "",
            summary_upto=chat.summary_upto if keep_summary else 0,
        )
        s.add(branch)
    copies = {}
    try:
        used = {f["id"] for m in messages for f in m.files}
        used |= {c["file"] for m in messages for c in images(m)}
        for old in used:
            try:
                copies[old] = (await svc.files.copy(user.id, old, branch.id)).id
            except FileError as exc:
                if "storage" in str(exc):
                    raise HTTPException(400, str(exc))
                # Otherwise the file was deleted earlier; the branch goes without it.
        async with svc.db.write() as s:
            s.add_all(
                Message(
                    conversation_id=branch.id,
                    seq=m.seq,
                    role=m.role,
                    content=m.content,
                    files=[
                        {**f, "id": copies[f["id"]]}
                        for f in m.files
                        if f["id"] in copies
                    ],
                    meta={
                        **m.meta,
                        "cards": [
                            (
                                {**c, "file": copies.get(c["file"], "")}
                                if c.get("file")
                                else c
                            )
                            for c in m.meta.get("cards", [])
                        ],
                    },
                    created_at=m.created_at,
                )
                for m in messages
            )
    except BaseException:
        async with svc.db.write() as s:
            await s.execute(delete(Conversation).where(Conversation.id == branch.id))
        svc.files.unlink(copies.values())
        raise
    return chat_dict(branch)
