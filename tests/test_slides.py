"""Presentations: what the model may send, and the PowerPoint file made from it."""

import io

import pytest
from langchain_core.messages import HumanMessage
from PIL import Image
from pptx import Presentation
from pydantic import ValidationError

from anu.agent import budget
from anu.services.slides import Deck, Slide, SlidesArgs, counter, to_pptx
from tests.conftest import messages, new_chat
from tests.test_images import PNG, service  # noqa: F401
from tests.test_study import ask

CHART = {
    "labels": ["May", "June"],
    "series": [{"name": "Bill", "values": [6400, 1900]}],
    "unit": "₹",
}
SLIDES = [
    {"heading": "Bills fell in May", "points": ["Less sun, less bill", "छत पर सौर"]},
    {
        "layout": "columns",
        "heading": "Two ways to start",
        "columns": [
            {"heading": "Buy", "points": ["Cheaper"]},
            {"heading": "Rent", "points": ["Easier"]},
        ],
    },
    {
        "layout": "stats",
        "heading": "One number",
        "stats": [{"value": "62%", "label": "less paid"}],
    },
    {"layout": "chart", "heading": "May fell most", "chart": CHART, "source": "Bills"},
    {"layout": "table", "heading": "Check", "table": [["Roof", "Why"], ["Shade"]]},
    {"layout": "quote", "heading": "They said", "text": "It works", "points": ["A"]},
    {"layout": "section", "heading": "What next"},
    {"layout": "closing", "heading": "Look at your bill", "notes": "Thank them."},
]
DECK = {
    "title": "Solar at home",
    "subtitle": "One year on",
    "slides": SLIDES,
    "picture": "A roof in Jaipur at noon",
}


def opened(data: bytes):
    return Presentation(io.BytesIO(data))


def has_photo(file) -> bool:
    return any(s.shape_type == 13 for s in file.slides[0].shapes)


def said(page) -> str:
    return "\n".join(s.text_frame.text for s in page.shapes if s.has_text_frame)


async def test_from_the_menu_to_powerpoint(client, llm, service):  # noqa: F811
    chat = await new_chat(client)
    llm.script = [[("make_slides", DECK)]]
    last = await ask(client, chat, text="Solar", make="slides")
    [card] = last["cards"]
    assert card["type"] == "slides" and "picture" not in card
    assert card["slides"][0]["layout"] == "title"
    assert card["slides"][0]["text"] == "One year on"
    assert (await client.get(f"/api/files/{card['file']}")).content == PNG
    assert llm.tools == [["make_slides"]]
    assert "8 slides" in llm.seen[0][-1].content + llm.seen[0][0].content

    card["slides"][1]["heading"] = "My own words"
    reply = await client.post("/api/slides", json=card)
    assert reply.status_code == 200
    assert "Solar%20at%20home.pptx" in reply.headers["content-disposition"]
    file = opened(reply.content)
    assert len(file.slides) == 9
    assert file.slides[1].shapes.title.text == "My own words"
    assert not has_photo(file)  # this one is broken, which must not stop the rest

    text = (await client.get(f"/api/chats/{chat}/export")).text
    assert "Bills fell in May" in text and "62% less paid" in text
    shared = (await client.post(f"/api/chats/{chat}/share")).json()["share_id"]
    seen = (await client.get(f"/api/shared/{shared}")).json()["messages"][-1]
    assert seen["cards"][0]["file"] == ""  # files stay private
    branch = await client.post(
        f"/api/chats/{chat}/branch", json={"message_id": last["id"]}
    )
    copy = (await messages(client, branch.json()["id"]))[-1]["cards"][0]["file"]
    assert copy and copy != card["file"]


async def test_own_photo_stays_with_its_owner(client, other, llm):
    chat = await new_chat(client)
    picture = io.BytesIO()
    Image.new("RGB", (300, 90), "teal").save(picture, "PNG")
    sent = await client.post(
        "/api/files",
        files={"file": ("me.png", picture.getvalue())},
        data={"chat_id": chat},
    )
    llm.script = [[("make_slides", DECK | {"own_picture": True})]]
    files = [sent.json()["id"]]
    last = await ask(client, chat, text="Solar", make="slides", files=files)
    [card] = last["cards"]
    assert card["file"] == files[0]
    assert has_photo(opened((await client.post("/api/slides", json=card)).content))
    reply = await other.post("/api/slides", json=card)
    assert reply.status_code == 200
    assert not has_photo(opened(reply.content))


def test_everything_can_be_edited_in_powerpoint():
    file = opened(to_pptx(SlidesArgs.model_validate(DECK)))
    pages = list(file.slides)
    assert [p.shapes.title.text for p in pages[1:]] == [s["heading"] for s in SLIDES]
    assert "छत पर सौर" in said(pages[1])
    chart = next(s for s in pages[4].shapes if s.has_chart).chart
    assert list(chart.plots[0].series[0].values) == [6400, 1900]
    assert chart.value_axis.minimum_scale == 0
    assert "Source: Bills" in said(pages[4])
    table = next(s for s in pages[5].shapes if s.has_table).table
    assert [c.text for c in table.rows[1].cells] == ["Shade", ""]  # evened out
    assert pages[8].notes_slide.notes_text_frame.text == "Thank them."


@pytest.mark.parametrize("kind", ["bar", "line", "pie"])
def test_each_chart_shows_its_unit(kind):
    from lxml import etree

    chart = {**CHART, "kind": kind, "unit": "%"}
    slide = {"layout": "chart", "heading": "H", "chart": chart}
    file = opened(to_pptx(Deck(title="T", slides=[slide])))
    shape = next(s for s in file.slides[0].shapes if s.has_chart)
    xml = etree.tostring(shape.chart._chartSpace).decode()
    assert xml.count("#,##0&quot;%&quot;") >= (3 if kind == "pie" else 2)


def test_units():
    assert counter("₹", True) == '"₹"#,##0'
    assert counter("Rs", True) == '"Rs "#,##0'
    assert counter("%", False) == '#,##0.0#"%"'
    assert counter("lakh", True) == '#,##0" lakh"'
    assert counter("", True) == "#,##0"


def test_the_slides_a_user_removed_stay_removed():
    deck = Deck.model_validate({"title": "T", "slides": SLIDES[1:2]})
    assert len(opened(to_pptx(deck)).slides) == 1


def test_mistakes_of_a_weak_model():
    # The wrong layout name, but the content of another one.
    assert Slide(heading="H", stats=[{"value": "1", "label": "x"}]).layout == "stats"
    # A layout without its content is shown as text.
    assert Slide(layout="chart", heading="H", points=["a"]).layout == "points"
    with pytest.raises(ValidationError):
        Slide(heading="H")
    with pytest.raises(ValidationError):
        bad = CHART | {"labels": ["May", "June", "July"]}
        Slide(layout="chart", heading="H", chart=bad)
    pie = CHART | {"kind": "pie"}
    pie["series"] = [{"name": "a", "values": [-1, 2]}]
    assert Slide(layout="chart", heading="H", chart=pie).chart.kind == "bar"


def test_odd_text_does_not_break_the_file():
    long, stat = "word " * 99, {"value": "W" * 14, "label": "l"}
    slides = [
        {"heading": "a\x00b & <c>", "text": long, "points": ["p" * 180] * 7},
        {"layout": "stats", "heading": "h" * 160, "stats": [stat] * 4},
        {"layout": "table", "heading": "T", "table": [["x" * 200] * 9] * 10},
        {"layout": "title", "heading": "ا ب", "text": "", "points": ["日本語" * 30]},
    ]
    file = opened(to_pptx(Deck(title="\x01", slides=slides)))
    assert file.slides[0].shapes.title.text == "ab & <c>"


def test_only_sent_when_wanted():
    def needs(text):
        return budget.needed({"make_slides"}, [HumanMessage(text)])

    assert needs("Hello there") == set()
    for text in ("make a ppt on UPI", "Power point for class", "investor pitch deck"):
        assert needs(text) == {"make_slides"}, text
