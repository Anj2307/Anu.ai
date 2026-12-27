"""Reading files: attached documents, scans, photos and office files."""

import io
import zipfile

import pytest
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont

from anu.agent.llm import LLMError
from anu.services import ocr
from anu.services.files import detect, extract_text
from tests.conftest import messages, new_chat, say

CV = b"Asha Verma, civil engineer. Built two bridges in Kerala. Plays chess."


async def attach(client, chat, name, data):
    reply = await client.post(
        "/api/files", files={"file": (name, data)}, data={"chat_id": chat}
    )
    assert reply.status_code == 200, reply.text
    return reply.json()["id"]


async def test_an_attached_file_is_read_without_shared_words(client, llm):
    chat = await new_chat(client)
    file = await attach(client, chat, "cv.txt", CV)
    await say(client, chat, "tell me about this persn", files=[file])
    assert "two bridges" in llm.seen[-1][0].content
    # Also for later questions, which do not carry the file any more.
    await say(client, chat, "and hobbies?")
    assert "Plays chess" in llm.seen[-1][0].content


async def test_a_search_without_matches_shows_the_document(client, llm):
    chat = await new_chat(client)
    file = await attach(client, chat, "cv.txt", CV)
    llm.script = [[("search_documents", {"query": "person name"})], "Asha"]
    await say(client, chat, "Who?", files=[file])
    assert "two bridges" in llm.seen[-1][-1].content
    assert (await messages(client, chat))[-1]["content"] == "Asha"


def scan(*lines, kind="PNG"):
    picture = Image.new("RGB", (1000, 80 + 70 * len(lines)), "white")
    draw = ImageDraw.Draw(picture)
    for i, line in enumerate(lines):
        font = ImageFont.load_default(36)
        draw.text((60, 40 + 70 * i), line, "black", font)
    out = io.BytesIO()
    picture.save(out, kind)
    return out.getvalue()


@pytest.mark.parametrize("kind", ["PNG", "PDF"])
def test_scans_are_read(kind):
    data = scan("Invoice number 48213", "Total due 12,299 rupees", kind=kind)
    text = extract_text(detect("scan", data)[1], data, "en")
    assert "48213" in text and "12,299" in text


async def test_text_in_a_picture_reaches_the_model(client, llm, monkeypatch):
    monkeypatch.setattr(ocr, "read", lambda *a, **k: {0: "Gate 14, seat 22F"})
    chat = await new_chat(client)
    file = await attach(client, chat, "pass.png", scan("x"))
    await say(client, chat, "Which seat?", files=[file])
    assert "seat 22F" in str(llm.seen[-1][-1].content)


async def test_pages_not_reached_are_admitted(monkeypatch):
    pages = [Image.new("RGB", (200, 200), "white") for _ in range(3)]
    out = io.BytesIO()
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:])
    monkeypatch.setattr(ocr, "read", lambda *a, **k: {0: "First page"})
    text = extract_text("application/pdf", out.getvalue(), "en")
    assert "First page" in text and "2 scanned pages were not read" in text


async def test_a_damaged_picture_is_still_accepted(app, client):
    app.state.services.files.ocr_language = "en"
    await attach(client, await new_chat(client), "a.png", b"\x89PNG\r\n\x1a\nbroken")


def office(parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, xml in parts.items():
            archive.writestr(name, xml)
    return out.getvalue()


def read_office(data):
    kind, mime = detect("file", data)
    assert kind == "document"
    return extract_text(mime, data)


def test_word_files_are_read():
    cell = "<w:tc><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:tc>"
    body = (
        "<w:p><w:r><w:t>Dear </w:t></w:r><w:r><w:t>Asha</w:t></w:r></w:p>"
        f"<w:tbl><w:tr>{cell.format('Rent')}{cell.format('900')}</w:tr></w:tbl>"
    )
    xml = f'<w:document xmlns:w="w"><w:body>{body}</w:body></w:document>'
    assert read_office(office({"word/document.xml": xml})) == "Dear Asha\nRent | 900"


def test_slides_are_read_in_order():
    slide = '<s xmlns:a="a"><a:p><a:r><a:t>{}</a:t></a:r></a:p></s>'
    parts = {f"ppt/slides/slide{n}.xml": slide.format(f"T{n}") for n in (10, 2, 1)}
    text = read_office(office({"ppt/presentation.xml": "<p/>", **parts}))
    assert text.split() == [
        "Slide",
        "1",
        "T1",
        "Slide",
        "2",
        "T2",
        "Slide",
        "10",
        "T10",
    ]


def test_spreadsheets_are_read():
    book = Workbook()
    book.active.title = "Marks"
    book.active.append(["Name", "Score"])
    book.active.append(["Asha", 91.5])
    out = io.BytesIO()
    book.save(out)
    text = read_office(out.getvalue())
    assert "Sheet: Marks" in text and "Asha | 91.5" in text


def test_mixed_digits_become_one_kind():
    assert ocr.same_digits("रोल २2०145, 12,299") == "रोल 220145, 12,299"
    assert ocr.same_digits("वर्ष २०२६") == "वर्ष २०२६"


async def test_the_text_is_used_when_no_model_can_see(client, llm, monkeypatch):
    monkeypatch.setattr(ocr, "read", lambda *a, **k: {0: "Gate 14, seat 22F"})
    chat = await new_chat(client)
    file = await attach(client, chat, "pass.png", scan("x"))
    llm.script = [LLMError("busy"), "Seat 22F"]
    events = await say(client, chat, "Which seat?", files=[file])
    assert events[-1]["message"]["content"] == "Seat 22F"
    asked = llm.seen[-1][-1].content
    assert isinstance(asked, str) and "seat 22F" in asked and not llm.vision


async def test_a_picture_without_text_needs_a_model_that_sees(client, llm):
    chat = await new_chat(client)
    file = await attach(client, chat, "cat.png", scan("x"))
    llm.script = [LLMError("busy")]
    events = await say(client, chat, "What is this?", files=[file])
    assert events[-1]["message"]["error"] == "busy"
