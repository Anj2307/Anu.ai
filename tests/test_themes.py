"""Looks made from the user's own words: whatever the model picks can be read."""

import random

import pytest
from langchain_core.messages import HumanMessage
from pydantic import ValidationError

from anu.agent import budget
from anu.services.themes import ThemeArgs, colours, contrast
from tests.conftest import new_chat
from tests.test_study import ask

NIGHT = {
    "name": "Night hills",
    "mode": "dark",
    "background": "0B1D3A",
    "accent": "#fc6",
    "glow": "#3355AA",
    "second_glow": "#224433",
    "piece": "star",
    "move": "twinkle",
}


async def test_a_look_from_the_menu(client, llm):
    llm.script = [[("make_theme", NIGHT)]]
    chat = await new_chat(client)
    last = await ask(client, chat, text="Night sky over hills", make="theme")
    [card] = last["cards"]
    assert card["type"] == "theme" and card["title"] == "Night hills" and card["dark"]
    assert card["colours"]["brand"] == "#ffcc66" and card["piece"] == "star"
    assert llm.tools == [["make_theme"]]
    text = (await client.get(f"/api/chats/{chat}/export")).text
    assert "Night hills" in text


def test_text_can_be_read_whatever_the_model_picks():
    dice = random.Random(7)
    for i in range(300):
        picked = {
            k: f"#{dice.randrange(1 << 24):06x}" for k in ("background", "accent")
        }
        if i % 5 == 0:
            picked["accent"] = picked["background"]  # the worst a model can do
        mode = ("dark", "light")[i % 2]
        c = colours(ThemeArgs.model_validate({**NIGHT, **picked, "mode": mode}))
        for ground in ("bg", "side", "raised", "bubble"):
            assert contrast(c["ink"], c[ground]) >= 7, (picked, mode, ground)
            assert contrast(c["soft"], c[ground]) >= 4.5, (picked, mode, ground)
            assert contrast(c["brand"], c[ground]) >= 4.5, (picked, mode, ground)
        for button in ("brand", "brand-2"):
            assert contrast(c["on-brand"], c[button]) >= 4.5, (picked, mode, button)


@pytest.mark.parametrize("bad", ["blue", "#12", "url(x)", "#12345g", "#123456;x"])
def test_only_real_colours(bad):
    with pytest.raises(ValidationError):
        ThemeArgs.model_validate(NIGHT | {"accent": bad})


def test_only_sent_when_wanted():
    def needs(text):
        return budget.needed({"make_theme"}, [HumanMessage(text)])

    assert needs("Hello there") == set()
    assert needs("Make the theme like a rainy evening") == {"make_theme"}
