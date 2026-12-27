import json

import pytest
from pydantic import ValidationError

from anu.services.study import FlowchartArgs, GameArgs, Question
from tests.conftest import messages, new_chat

QUIZ = {
    "title": "Planets",
    "questions": [
        {
            "question": "Largest planet?",
            "options": ["Mars", "Jupiter", "Venus"],
            "answer": "Jupiter",
            "explanation": "It is bigger than all the others together.",
        }
    ],
}
CHART = {
    "title": "Tea",
    "steps": [
        {"id": "a", "text": "Boil water", "kind": "start"},
        {"id": "b", "text": "Sweet?", "kind": "decision"},
        {"id": "c", "text": "Serve", "kind": "end"},
    ],
    "links": [
        {"source": "a", "target": "b"},
        {"source": "b", "target": "c", "label": "Yes"},
    ],
}
PAIRS = [{"term": f"Term {i}", "clue": f"Clue {i}"} for i in range(4)]


async def ask(client, chat, **body):
    reply = await client.post(f"/api/chats/{chat}/run", json=body)
    assert reply.status_code == 200, reply.text
    return (await messages(client, chat))[-1]


async def test_menu_offers_one_tool_and_shows_its_card(client, llm):
    chat = await new_chat(client)
    llm.script = [[("make_quiz", QUIZ)]]
    last = await ask(client, chat, text="Planets", make="quiz")
    [card] = last["cards"]
    assert card["type"] == "quiz" and card["id"] and last["content"] == ""
    assert sorted(card["questions"][0]["options"]) == ["Jupiter", "Mars", "Venus"]
    assert llm.tools == [["make_quiz"]]
    assert "quiz maker" in llm.seen[0][0].content
    await ask(client, chat, text="Explain question 1")
    assert "make_quiz" in llm.tools[-1] and "calculator" in llm.tools[-1]
    assert "Largest planet" in str(llm.seen[-1])  # so follow-up questions work


async def test_works_in_a_normal_chat(client, llm):
    llm.script = [[("make_flowchart", CHART)], "Here is how"]
    last = await ask(client, await new_chat(client), text="Draw how tea is made")
    assert last["cards"][0]["type"] == "flowchart" and last["content"] == "Here is how"


async def test_bad_content_is_corrected_by_the_model(client, llm):
    wrong = json.loads(json.dumps(QUIZ))
    wrong["questions"][0]["answer"] = "Pluto"
    good = f"Sure!\n```json\n{json.dumps(QUIZ)}\n```"
    llm.script = [[("make_quiz", wrong)], good]
    last = await ask(client, await new_chat(client), text="Planets", make="quiz")
    assert last["cards"][0]["questions"][0]["answer"] == "Jupiter"
    assert "must be one of the options" in llm.seen[1][-1].content
    assert llm.tools[1] == []  # for models that cannot call tools


async def test_gives_up_with_a_clear_message(client, llm):
    llm.script = ["no", "{broken", "still no"]
    last = await ask(client, await new_chat(client), text="Planets", make="quiz")
    assert "could not make this" in last["error"] and not last["cards"]
    assert len(llm.seen) == 3


@pytest.mark.parametrize("kind", ["match", "guess"])
async def test_games_are_the_kind_that_was_picked(client, llm, kind):
    llm.script = [[("make_game", {"title": "T", "pairs": PAIRS})]]
    last = await ask(client, await new_chat(client), text="Physics", make=kind)
    assert last["cards"][0]["kind"] == kind and len(last["cards"][0]["pairs"]) == 4


async def test_attached_notes_are_used_even_without_matching_words(client, llm):
    chat = await new_chat(client)
    notes = "\n\n".join(f"Fact {i}: " + "photosynthesis " * 70 for i in range(20))
    form = {"file": ("notes.txt", notes.encode())}
    upload = await client.post("/api/files", files=form, data={"chat_id": chat})
    llm.script = [[("make_quiz", QUIZ)]]
    body = {"text": "Test me", "files": [upload.json()["id"]], "make": "quiz"}
    await ask(client, chat, **body)
    prompt = llm.seen[0][0].content
    assert prompt.count("[notes.txt, part") == 12
    assert "Fact 0" in prompt and "Fact 17" in prompt


async def test_shared_and_downloaded_chats_keep_the_cards(client, llm):
    chat = await new_chat(client)
    llm.script = [[("make_quiz", QUIZ)], [("make_flowchart", CHART)]]
    await ask(client, chat, text="Planets", make="quiz")
    await ask(client, chat, text="Tea", make="flowchart")
    share = (await client.post(f"/api/chats/{chat}/share")).json()["share_id"]
    shared = (await client.get(f"/api/shared/{share}")).json()["messages"]
    assert [c["type"] for m in shared for c in m["cards"]] == ["quiz", "flowchart"]
    file = (await client.get(f"/api/chats/{chat}/export")).text
    assert "**Answer: Jupiter**" in file and "Sweet? -> (Yes) Serve" in file


def question(options, answer):
    return Question(question="Q", options=options, answer=answer).answer


def test_answers_are_matched_to_an_option():
    assert question(["Red", "Blue"], "blue") == "Blue"
    assert question(["A) Red", "B) Blue"], "B) Blue") == "Blue"
    assert question(["Red", "Blue"], "B") == "Blue"
    assert question(["C", "A"], "A") == "A"
    for options, answer in ((["Red", "red"], "Red"), (["Red", "Blue"], "D")):
        with pytest.raises(ValidationError):
            question(options, answer)


def test_charts_and_games_must_be_complete():
    links = CHART["links"]
    for broken in (links[:1], [*links, {"source": "c", "target": "x"}]):
        with pytest.raises(ValidationError):
            FlowchartArgs(**{**CHART, "links": broken})
    with pytest.raises(ValidationError):
        GameArgs(kind="match", title="T", pairs=[PAIRS[0]] * 3)
