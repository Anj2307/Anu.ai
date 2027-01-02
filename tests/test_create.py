import pytest
from pydantic import ValidationError

from anu.agent import budget
from anu.services import images
from anu.services.create import PostArgs
from tests.conftest import messages, new_chat
from tests.test_images import PNG, service  # noqa: F401
from tests.test_study import ask

POST = {
    "title": "Monsoon chai",
    "slides": [{"headline": "Rain outside. Chai inside.", "text": "Ginger, 20 rupees"}],
    "caption": "The rain started before the chai did.",
    "hashtags": ["#Chai", "chai", "monsoon mood", "बारिश", "##"],
    "picture": "A steaming glass of tea by a wet window",
}
DRAFTS = {
    "channel": "email",
    "title": "Diwali",
    "drafts": [{"label": "Warm", "text": "Happy Diwali \u2014 come home soon."}],
}
IDEAS = {
    "title": "Cafe names",
    "ideas": [
        {"name": f"Name {i}", "pitch": "P", "first_step": "Ask", "kind": "wild"}
        for i in range(3)
    ],
}


async def test_post_has_a_photo_and_clean_hashtags(client, llm, service):  # noqa: F811
    chat = await new_chat(client)
    llm.script = [[("make_post", POST)]]
    last = await ask(client, chat, text="Monsoon chai", make="instagram")
    [card] = last["cards"]
    assert card["type"] == "post" and card["look"] == "photo"
    assert card["hashtags"] == ["chai", "monsoonmood", "बारिश"]
    assert "picture" not in card
    assert (await client.get(f"/api/files/{card['file']}")).content == PNG
    assert "no text" in service["asked"][0].url.path
    assert llm.tools == [["make_post"]]
    text = (await client.get(f"/api/chats/{chat}/export")).text
    assert "#monsoonmood" in text and "Chai inside" in text


async def test_post_still_comes_without_the_image_service(client, llm, monkeypatch):
    async def broken(*args):
        raise images.ImageError("The image service is busy.")

    monkeypatch.setattr(images, "draw", broken)
    llm.script = [[("make_post", POST)], "Here it is"]
    last = await ask(client, await new_chat(client), text="Instagram post about chai")
    assert last["cards"][0]["file"] == ""
    assert "no photo" in str(llm.seen[-1])


async def test_post_can_use_the_picture_the_user_sent(client, llm):
    chat = await new_chat(client)
    sent = await client.post(
        "/api/files", files={"file": ("me.png", PNG)}, data={"chat_id": chat}
    )
    llm.script = [[("make_post", POST | {"own_picture": True})]]
    file = sent.json()["id"]
    last = await ask(client, chat, text="Caption it", make="instagram", files=[file])
    assert last["cards"][0]["file"] == file

    shared = (await client.post(f"/api/chats/{chat}/share")).json()["share_id"]
    seen = (await client.get(f"/api/shared/{shared}")).json()["messages"][-1]
    assert seen["cards"][0]["file"] == ""  # files stay private
    branch = await client.post(
        f"/api/chats/{chat}/branch", json={"message_id": last["id"]}
    )
    copy = (await messages(client, branch.json()["id"]))[-1]["cards"][0]["file"]
    assert copy and copy != file


async def test_messages_go_where_the_menu_says(client, llm):
    llm.script = [[("write_messages", DRAFTS)]]
    chat = await new_chat(client)
    last = await ask(client, chat, text="Diwali wishes", make="whatsapp")
    [card] = last["cards"]
    assert card["channel"] == "whatsapp"
    assert card["drafts"][0]["text"] == "Happy Diwali, come home soon."


async def test_ideas_in_a_normal_chat(client, llm):
    llm.script = [[("give_ideas", IDEAS)], "Pick one"]
    chat = await new_chat(client)
    last = await ask(client, chat, text="Give me creative names for a cafe")
    assert last["cards"][0]["type"] == "ideas" and last["content"] == "Pick one"
    assert "give_ideas" in llm.tools[0] and "make_post" not in llm.tools[0]


async def test_weak_model_may_answer_in_json(client, llm):
    llm.script = ["no", f"```json\n{__import__('json').dumps(IDEAS)}\n```"]
    last = await ask(client, await new_chat(client), text="Names", make="ideas")
    assert last["cards"][0]["ideas"][0]["name"] == "Name 0"
    assert "Mix safe, fresh and wild" in llm.seen[1][-1].content


def test_a_post_needs_words():
    with pytest.raises(ValidationError):
        PostArgs.model_validate(POST | {"slides": []})
    with pytest.raises(ValidationError):
        PostArgs.model_validate(POST | {"look": "spinning"})


def test_only_sent_when_wanted():
    from langchain_core.messages import HumanMessage

    names = {"make_post", "write_messages", "give_ideas"}
    needs = lambda text: budget.needed(names, [HumanMessage(text)])  # noqa: E731
    assert needs("Hello there") == set()
    assert needs("Make an Instagram post for my shop") == {"make_post"}
    assert needs("Birthday wish for my sister") == {"write_messages"}
