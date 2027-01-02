"""Things to post, send and get inspired by: Instagram posts, messages and ideas.

The model writes the words and picks a look. The picture itself is drawn in the browser
by web/js/design.js, so every script and emoji comes out right and the user can change
it. Nothing is posted or sent from here: the user does that in their own app.
"""

import logging
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from anu.core.db import new_id
from anu.services import images
from anu.services.study import Title
from anu.services.study import text as words

log = logging.getLogger(__name__)


class Slide(BaseModel):
    headline: words(90) = Field(description="Up to 8 words that stop the scroll")
    text: words(240, 0) = Field("", description="One or two short lines below it")


class PostArgs(BaseModel):
    title: Title = Field(description="A short name for this post")
    slides: list[Slide] = Field(
        min_length=1,
        max_length=10,
        description="One for a single picture, 3 to 8 for a carousel",
    )
    caption: words(2000) = Field(description="Without the hashtags")
    hashtags: list[words(60)] = Field(default_factory=list, max_length=30)
    look: Literal["photo", "bold", "elegant", "playful", "minimal", "subtitle"] = Field(
        "photo",
        description="subtitle: a line of text over the user's own picture, as in films",
    )
    colour: Literal["forest", "ocean", "sunset", "berry", "gold", "mono"] = "forest"
    shape: Literal["portrait", "square", "story"] = "portrait"
    brand: words(40, 0) = Field("", description="Name or handle, only if the user gave")
    picture: words(700, 0) = Field(
        "",
        description="In English, a photo for the background: subject, place, light, "
        "angle. No words in it. Empty for a design without a photo",
    )
    own_picture: bool = Field(
        False, description="True to use the picture the user sent instead"
    )

    @field_validator("hashtags")
    @classmethod
    def tidy(cls, tags):
        # Letters, marks and digits of any script; Instagram allows no more than that.
        clean = ["".join(re.findall(r"[^\s#.,;:!?'\"()&/-]", t)) for t in tags]
        return list({t.casefold(): t for t in clean if t}.values())


class Draft(BaseModel):
    label: words(40) = Field(description="How this one sounds, e.g. Warm or Funny")
    text: words(3000) = Field(description="The whole message, ready to send")
    subject: words(150, 0) = Field("", description="For emails only")


class MessageArgs(BaseModel):
    channel: Literal["whatsapp", "email"]
    title: Title
    drafts: list[Draft] = Field(min_length=1, max_length=5)


class Idea(BaseModel):
    name: words(80)
    pitch: words(400) = Field(description="What it is, in two sentences")
    first_step: words(250) = Field(description="What to do today to start")
    kind: Literal["safe", "fresh", "wild"] = Field(
        description="safe: proven. fresh: few do it. wild: surprising but possible"
    )


class IdeasArgs(BaseModel):
    title: Title
    ideas: list[Idea] = Field(min_length=2, max_length=12)


async def background(ctx, a: PostArgs) -> tuple[str, str]:
    """The id of the picture to put behind the words, and what to tell the model."""
    if a.own_picture:
        if file := await images.newest_file(ctx):
            return file.id, ""
        return "", " There was no picture in this chat, so it has none."
    if not a.picture or ctx.services.settings.anu_image_model == "off":
        return "", ""
    shape = "square" if a.shape == "square" else "tall"
    prompt = f"{a.picture}. Room for words, no text, no letters, no logo."
    try:
        return (await images.draw(ctx, prompt, shape)).id, ""
    except images.ImageError as exc:
        # The design also works without a photo, and the user can add their own.
        log.info("Post made without a photo")
        return "", f" It has no photo: {exc}"


async def make_post(ctx, a: PostArgs) -> str:
    file, note = await background(ctx, a)
    keep = a.model_dump(exclude={"picture", "own_picture"})
    ctx.card({**keep, "type": "post", "id": new_id(), "file": file})
    return "The design and caption are on the user's screen. Do not repeat them." + note


async def write_messages(ctx, a: MessageArgs) -> str:
    ctx.card({**a.model_dump(), "type": "messages", "id": new_id()})
    return "The drafts are on the user's screen, with a button to open them in the app."


async def give_ideas(ctx, a: IdeasArgs) -> str:
    ctx.card({**a.model_dump(), "type": "ideas", "id": new_id()})
    return "The ideas are on the user's screen now. Do not repeat them."


CARDS = {"post", "messages", "ideas"}
MAKERS = {
    "instagram": "make_post",
    "whatsapp": "write_messages",
    "email": "write_messages",
    "ideas": "give_ideas",
}
FIXED = {"whatsapp": {"channel": "whatsapp"}, "email": {"channel": "email"}}


def as_markdown(card: dict) -> str:
    """For downloaded chats."""
    lines = [f"### {card['title']}"]
    if card["type"] == "post":
        lines += [f"- **{s['headline']}** {s['text']}" for s in card["slides"]]
        lines += [card["caption"], " ".join(f"#{t}" for t in card["hashtags"])]
    elif card["type"] == "messages":
        for d in card["drafts"]:
            subject = f"Subject: {d['subject']}\n\n" * bool(d["subject"])
            lines.append(f"**{d['label']}**\n\n{subject}{d['text']}")
    else:
        for i in card["ideas"]:
            lines.append(f"- **{i['name']}** {i['pitch']} Start: {i['first_step']}")
    return "\n\n".join(lines) if card["type"] != "ideas" else "\n".join(lines)
