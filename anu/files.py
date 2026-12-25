"""Uploads: validation, storage on disk, text extraction and document search."""

import asyncio
import base64
import io
import logging
from pathlib import Path

from sqlalchemy import and_, func, or_, select

from anu.db import Chunk, File, new_id
from anu.search import Bm25

log = logging.getLogger(__name__)
CHUNK, OVERLAP = 1200, 150
MAX_TEXT = 2_000_000
MAX_PAGES = 500
IMAGE_TYPES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"GIF8": "image/gif",
}
TEXT_SUFFIXES = {
    ".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html", ".css", ".java",
    ".c", ".cpp", ".sql", ".yaml", ".yml", ".xml", ".log",
}  # fmt: skip


class FileError(Exception):
    pass


def detect(name: str, data: bytes) -> tuple[str, str]:
    """Decide the type from the content, never from what the browser claims."""
    for magic, mime in IMAGE_TYPES.items():
        if data.startswith(magic):
            return "image", mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image", "image/webp"
    if data.startswith(b"%PDF-"):
        return "document", "application/pdf"
    if Path(name).suffix.lower() in TEXT_SUFFIXES and b"\0" not in data[:4096]:
        return "document", "text/plain"
    raise FileError("Only images, PDFs and text or code files are supported.")


def extract_text(mime: str, data: bytes) -> str:
    if mime != "application/pdf":
        return data.decode("utf-8", errors="replace")[:MAX_TEXT]
    from pypdf import PdfReader

    parts, size = [], 0
    for page in PdfReader(io.BytesIO(data)).pages[:MAX_PAGES]:
        parts.append(page.extract_text() or "")
        size += len(parts[-1])
        if size > MAX_TEXT:
            break
    return "\n\n".join(parts)[:MAX_TEXT].replace("\0", "")


def split_text(text: str) -> list[str]:
    """Overlapping chunks that prefer to end at a paragraph, line or sentence."""
    chunks, start = [], 0
    text = text.strip()
    while start < len(text):
        end = min(start + CHUNK, len(text))
        if end < len(text):
            for mark in ("\n\n", "\n", ". ", "\u0964", "\u3002", " "):
                cut = text.rfind(mark, start + CHUNK // 2, end)
                if cut > 0:
                    end = cut + len(mark)
                    break
        if piece := text[start:end].strip():
            chunks.append(piece)
        if end >= len(text):
            break
        start = end - OVERLAP
    return chunks


class Files:
    def __init__(self, db, data_dir: Path, user_quota: int):
        self.db = db
        self.root = data_dir / "files"
        self.quota = user_quota
        self._indexes: dict[tuple, tuple[Bm25, list]] = {}

    def path(self, file_id: str) -> Path:
        return self.root / file_id[:2] / file_id

    async def save(
        self, user_id, name, data: bytes, conversation_id=None, project_id=None
    ) -> File:
        if not data:
            raise FileError("The file is empty.")
        kind, mime = detect(name, data)
        chunks = []
        if kind == "document":
            try:
                text = await asyncio.to_thread(extract_text, mime, data)
            except Exception as exc:
                raise FileError("This file could not be read.") from exc
            chunks = split_text(text)
            if not chunks:
                raise FileError("No text was found. Scanned PDFs are not supported.")

        file = File(
            id=new_id(),
            user_id=user_id,
            conversation_id=conversation_id,
            project_id=project_id,
            name=Path(name).name[:200] or "file",
            mime=mime,
            kind=kind,
            size=len(data),
        )
        path = self.path(file.id)
        await asyncio.to_thread(self._write, path, data)
        try:
            async with self.db.write() as s:
                used = await s.scalar(
                    select(func.sum(File.size)).where(File.user_id == user_id)
                )
                if (used or 0) + len(data) > self.quota:
                    raise FileError("Your storage is full. Delete some files first.")
                s.add(file)
                await s.flush()
                s.add_all(
                    Chunk(file_id=file.id, ord=i, text=t) for i, t in enumerate(chunks)
                )
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return file

    async def copy(self, user_id: str, file_id: str, conversation_id: str) -> File:
        async with self.db.read() as s:
            file = await s.get(File, file_id)
        if file is None or file.user_id != user_id:
            raise FileError("File not found.")
        try:
            data = await asyncio.to_thread(self.path(file_id).read_bytes)
        except FileNotFoundError:
            raise FileError("File not found.")
        return await self.save(user_id, file.name, data, conversation_id)

    @staticmethod
    def _write(path: Path, data: bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_bytes(data)
        partial.replace(path)

    async def delete(self, user_id: str, file_id: str):
        async with self.db.write() as s:
            file = await s.get(File, file_id)
            if file is None or file.user_id != user_id:
                raise FileError("File not found.")
            await s.delete(file)
        self.unlink([file_id])

    def unlink(self, file_ids):
        for file_id in file_ids:
            try:
                self.path(file_id).unlink(missing_ok=True)
            except OSError as exc:
                log.warning("Could not remove file %s: %s", file_id, exc)

    async def data_uri(self, file_id: str, mime: str) -> str | None:
        try:
            data = await asyncio.to_thread(self.path(file_id).read_bytes)
        except FileNotFoundError:
            return None
        return f"data:{mime};base64,{base64.b64encode(data).decode()}"

    async def documents(
        self, user_id: str, conversation_id: str, project_id: str | None = None
    ) -> list[File]:
        """Documents a chat may read: its own, its project's and the knowledge base."""
        shared = File.project_id.is_(None)
        if project_id:
            shared = or_(shared, File.project_id == project_id)
        async with self.db.read() as s:
            rows = await s.scalars(
                select(File)
                .where(
                    File.user_id == user_id,
                    File.kind == "document",
                    or_(
                        File.conversation_id == conversation_id,
                        and_(File.conversation_id.is_(None), shared),
                    ),
                )
                .order_by(File.created_at)
            )
            return list(rows)

    async def search(
        self, docs: list[File], query: str, k: int = 5, fill: bool = False
    ) -> list[dict]:
        """The best passages. With `fill`, others from all over make up the number."""
        if not docs:
            return []
        # Files never change after upload, so their ids fully identify the index.
        key = tuple(sorted(d.id for d in docs))
        if key not in self._indexes:
            names = {d.id: d.name for d in docs}
            async with self.db.read() as s:
                rows = await s.execute(
                    select(Chunk.file_id, Chunk.ord, Chunk.text)
                    .where(Chunk.file_id.in_(key))
                    .order_by(Chunk.file_id, Chunk.ord)
                )
                chunks = [
                    {"file": names[f], "part": o + 1, "text": t} for f, o, t in rows
                ]
            index = await asyncio.to_thread(Bm25, [c["text"] for c in chunks])
            while len(self._indexes) >= 50:
                self._indexes.pop(next(iter(self._indexes)))
            self._indexes[key] = (index, chunks)
        index, chunks = self._indexes[key]
        best = [i for i, _ in index.search(query, k)]
        if fill:
            step = max(1, len(chunks) / k)
            spread = [int(n * step) for n in range(min(k, len(chunks)))]
            best = sorted((best + [i for i in spread if i not in best])[:k])
        return [chunks[i] for i in best]
