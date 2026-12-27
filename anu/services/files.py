"""Uploads: validation, storage on disk, text extraction and document search."""

import asyncio
import base64
import io
import logging
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from sqlalchemy import and_, func, or_, select

from anu.core.db import Chunk, File, new_id
from anu.services import ocr
from anu.services.search import Bm25

log = logging.getLogger(__name__)
CHUNK, OVERLAP = 1200, 150
MAX_TEXT = 2_000_000
MAX_PAGES = 500
MAX_UNPACKED = 200 * 1024**2
SCANNED = 25  # a PDF page with fewer letters than this is read as a picture
OFFICE = {
    "word/document.xml": "application/vnd.openxmlformats-officedocument"
    ".wordprocessingml.document",
    "ppt/presentation.xml": "application/vnd.openxmlformats-officedocument"
    ".presentationml.presentation",
    "xl/workbook.xml": "application/vnd.openxmlformats-officedocument"
    ".spreadsheetml.sheet",
}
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
    if data.startswith(b"PK\x03\x04"):
        try:
            inside = set(zipfile.ZipFile(io.BytesIO(data)).namelist())
        except zipfile.BadZipFile as exc:
            raise FileError("This file is damaged.") from exc
        for part, mime in OFFICE.items():
            if part in inside:
                return "document", mime
    if Path(name).suffix.lower() in TEXT_SUFFIXES and b"\0" not in data[:4096]:
        return "document", "text/plain"
    raise FileError(
        "Only images, PDF, Word, Excel, PowerPoint and text or code files are "
        "supported."
    )


def pdf_text(data: bytes, language: str) -> str:
    from pypdf import PdfReader

    parts, size = [], 0
    for page in PdfReader(io.BytesIO(data)).pages[:MAX_PAGES]:
        parts.append(page.extract_text() or "")
        size += len(parts[-1])
        if size > MAX_TEXT:
            break
    scans = [i for i, p in enumerate(parts) if sum(map(str.isalnum, p)) < SCANNED]
    if scans:
        found = ocr.read(data, scans[: ocr.MAX_PAGES], language, seconds=150)
        for i, text in found.items():
            parts[i] = text or parts[i]
        if any(found.values()):
            note = "[Scanned pages were read by OCR, so small mistakes are possible.]"
            if missing := len(scans) - len(found):
                note += f"\n[{missing} scanned pages were not read: the file is long.]"
            parts.insert(0, note)
    return "\n\n".join(parts)


def xml_lines(xml: bytes) -> list[str]:
    """The paragraphs of a Word or PowerPoint part. Table rows become one line."""

    def text(node) -> str:
        out = ""
        for item in node.iter():
            kind = item.tag.rpartition("}")[2]
            out += {"t": item.text or "", "tab": "\t", "br": "\n"}.get(kind, "")
        return out

    lines = []

    def walk(node):
        for child in node:
            kind = child.tag.rpartition("}")[2]
            if kind == "p":
                lines.append(text(child))
            elif kind == "tr":
                cells = [c for c in child if c.tag.rpartition("}")[2] == "tc"]
                lines.append(" | ".join(text(c).strip() for c in cells))
            else:
                walk(child)

    walk(ElementTree.fromstring(xml))
    return lines


def office_text(mime: str, data: bytes) -> str:
    archive = zipfile.ZipFile(io.BytesIO(data))
    if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
        raise FileError("This file is too large to open.")
    if mime.endswith("sheet"):
        from openpyxl import load_workbook

        lines, size = [], 0
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        for sheet in book:
            lines.append(f"\nSheet: {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    lines.append(" | ".join("" if v is None else str(v) for v in row))
                    size += len(lines[-1])
                if size > MAX_TEXT:
                    return "\n".join(lines)
        return "\n".join(lines) if size else ""
    if mime.endswith("document"):
        return "\n".join(xml_lines(archive.read("word/document.xml")))
    slides = {
        int(found[1]): name
        for name in archive.namelist()
        if (found := re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name))
    }
    parts = {n: "\n".join(xml_lines(archive.read(slides[n]))) for n in sorted(slides)}
    return "\n\n".join(f"Slide {n}\n{t}" for n, t in parts.items() if t.strip())


def extract_text(mime: str, data: bytes, language: str = "") -> str:
    if mime.startswith("image/"):
        text = ocr.read(data, None, language, seconds=120).get(0, "")
    elif mime == "application/pdf":
        text = pdf_text(data, language)
    elif mime in OFFICE.values():
        text = office_text(mime, data)
    else:
        text = data.decode("utf-8", errors="replace")
    return text[:MAX_TEXT].replace("\0", "")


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
    def __init__(self, db, data_dir: Path, user_quota: int, ocr_language=""):
        self.db = db
        self.root = data_dir / "files"
        self.quota = user_quota
        self.ocr_language = ocr_language
        self._indexes: dict[tuple, tuple[Bm25, list]] = {}

    def path(self, file_id: str) -> Path:
        return self.root / file_id[:2] / file_id

    async def save(
        self,
        user_id,
        name,
        data: bytes,
        conversation_id=None,
        project_id=None,
        chunks: list[str] | None = None,
    ) -> File:
        """Checks, reads and stores a file. With `chunks` it is not read again."""
        if not data:
            raise FileError("The file is empty.")
        kind, mime = detect(name, data)
        if chunks is None:
            text = ""
            try:
                text = await asyncio.to_thread(
                    extract_text, mime, data, self.ocr_language
                )
            except FileError:
                raise
            except Exception as exc:
                log.warning("Could not read a %s file: %r", mime, exc)
                if kind == "document":
                    raise FileError("This file could not be read.") from exc
            chunks = split_text(text)
        if kind == "document" and not chunks:
            raise FileError("No text was found in this file, not even by OCR.")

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
        async with self.db.read() as s:
            rows = await s.scalars(
                select(Chunk.text).where(Chunk.file_id == file_id).order_by(Chunk.ord)
            )
            chunks = list(rows)
        return await self.save(user_id, file.name, data, conversation_id, chunks=chunks)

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

    async def text(self, file_id: str, limit: int) -> str:
        """The start of what was read in a file."""
        async with self.db.read() as s:
            parts = await s.scalars(
                select(Chunk.text)
                .where(Chunk.file_id == file_id)
                .order_by(Chunk.ord)
                .limit(limit // CHUNK + 1)
            )
            return "\n".join(parts)[:limit]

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
