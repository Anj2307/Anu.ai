import pytest

from anu.agent.plain import clean_card, no_dashes, split_next
from tests.conftest import messages, new_chat, say

D = "\u2014"


@pytest.mark.parametrize(
    "before, after",
    [
        (f"Yes {D} really", "Yes, really"),
        (f"Yes{D}really", "Yes, really"),
        (f"Open 9{D}5", "Open 9-5"),
        (f"{D} Gandhi", "- Gandhi"),
        (f"| a | {D} |", "| a | - |"),
        (f"Wait {D}.", "Wait."),
        (f"a {D} `x {D} y`", f"a, `x {D} y`"),
        (f"```\n{D}\n```", f"```\n{D}\n```"),
        ("2\u20133 days", "2\u20133 days"),
    ],
)
def test_long_dashes_go(before, after):
    assert no_dashes(before) == after


async def test_streamed_and_saved_replies_have_none(client, llm):
    llm.script = [f"Sure {D} here it is {D} done"]
    chat = await new_chat(client)
    events = await say(client, chat)
    shown = "".join(e["text"] for e in events if e["type"] == "token")
    saved = (await messages(client, chat))[-1]["content"]
    assert shown.strip() == saved == "Sure, here it is, done"


def test_cards_are_cleaned_but_not_programs():
    quiz = {"type": "quiz", "questions": [{"question": f"A {D} B"}]}
    assert clean_card(quiz)["questions"][0]["question"] == "A, B"
    page = {"type": "artifact", "kind": "html", "content": f"<p>{D}</p>"}
    assert clean_card(page) == page


def test_the_follow_up_is_found_however_it_is_closed():
    for ending in ("</next>", "<next>", "", "</next", " </next>\n"):
        assert split_next(f"Yes.\n<next>And why?{ending}") == ("Yes.", "And why?")
    assert split_next("Hi!\n<next>What can I help you with?</next>") == ("Hi!", "")
    assert split_next("a < b") == ("a < b", "")
    assert split_next("a <", arriving=True) == ("a ", "")
