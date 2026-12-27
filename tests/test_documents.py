import io

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

from anu.services import documents
from tests.conftest import messages, new_chat, new_client, say

TEXT = """# Monthly budget

नमस्ते, this is **the plan**.

1. Save first
2. Spend later

## Costs

| Item | Rupees | Code |
|------|--------|------|
| Rent | 12,000 | 007 |
| =1+1 | 500.5 | A1 |
"""


async def export(client, kind, content=TEXT, title="Budget: May"):
    body = {"title": title, "content": content, "format": kind}
    return await client.post("/api/export", json=body)


async def test_word(client):
    reply = await export(client, "docx")
    assert reply.status_code == 200
    assert "Budget%20May.docx" in reply.headers["content-disposition"]
    document = Document(io.BytesIO(reply.content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "Monthly budget" in text and "नमस्ते" in text and "Save first" in text
    assert document.tables[0].cell(1, 1).text == "12,000"


async def test_excel_keeps_numbers_and_never_formulas(client):
    reply = await export(client, "xlsx")
    sheet = load_workbook(io.BytesIO(reply.content))["Costs"]
    assert sheet["B2"].value == 12000 and sheet["B3"].value == 500.5
    assert sheet["C2"].value == "007"
    assert sheet["A3"].value == "=1+1" and sheet["A3"].data_type == "s"


async def test_pdf(client):
    reply = await export(client, "pdf")
    assert reply.status_code == 200 and reply.content.startswith(b"%PDF")
    text = PdfReader(io.BytesIO(reply.content)).pages[0].extract_text()
    assert "Monthly budget" in text and "Rent" in text and "Save first" in text


async def test_awkward_content_still_makes_files(client):
    lists = "- a\n    - b\n        - c\n\n"
    table = "|a|b|\n|-|-|\n|1|\n\n"
    odd = lists + table + "```\ncode\x07\n```\n" + "x" * 500
    for kind in documents.TYPES:
        assert (await export(client, kind, odd)).status_code == 200, kind


async def test_export_needs_sign_in(app):
    async with new_client(app) as stranger:
        assert (await export(stranger, "pdf")).status_code == 401


async def test_the_agent_makes_an_artifact(client, llm):
    page = {"title": "Timer", "kind": "html", "content": "<h1>Hi</h1>" * 30}
    llm.script = [[("create_artifact", page)], "Made it"]
    chat = await new_chat(client)
    await say(client, chat, "make me a timer page")
    last = (await messages(client, chat))[-1]
    assert last["cards"][0]["kind"] == "html" and last["content"] == "Made it"
    assert last["trail"][0]["detail"] == "Timer, html"


async def test_previews_are_locked_away(client):
    reply = await client.post("/api/preview", files={"html": (None, "<p>x</p>")})
    policy = reply.headers["content-security-policy"]
    assert reply.text == "<p>x</p>" and policy.startswith("sandbox allow-scripts;")
    assert "default-src 'none'" in policy and "allow-same-origin" not in policy
