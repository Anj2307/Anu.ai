"""Things to learn with: quizzes, flashcards, flowcharts and small games.

The model only writes the content. It is checked here and drawn by web/learn.js, so a
weak model cannot produce a quiz without a right answer or a chart with loose ends.
"""

import random
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from anu.core.db import new_id


def text(limit: int, least: int = 1):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=least, max_length=limit),
    ]


Title = text(120)
LETTERED = re.compile(r"^\(?[A-Fa-f][).:]\s+")


class Question(BaseModel):
    question: text(500)
    options: list[text(300)] = Field(min_length=2, max_length=6)
    answer: text(300) = Field(description="The right option, copied exactly")
    explanation: text(600, 0) = Field("", description="Why it is right, in a sentence")

    @model_validator(mode="after")
    def check(self):
        if all(LETTERED.match(o) for o in self.options):
            self.options = [LETTERED.sub("", o) for o in self.options]
        folded = [o.casefold() for o in self.options]
        if len(set(folded)) != len(folded):
            raise ValueError("two options are the same")
        answer = self.answer.casefold()
        if answer not in folded:
            answer = LETTERED.sub("", self.answer).casefold()
        if answer not in folded and re.fullmatch(r"\(?[a-f][).:]?", answer):
            place = ord(answer.strip("().:")) - ord("a")
            answer = folded[place] if place < len(folded) else answer
        if answer not in folded:
            raise ValueError("the answer must be one of the options")
        self.answer = self.options[folded.index(answer)]
        return self


class QuizArgs(BaseModel):
    title: Title
    questions: list[Question] = Field(min_length=1, max_length=20)


class Flashcard(BaseModel):
    front: text(300) = Field(description="A question or term")
    back: text(600) = Field(description="The answer, short")


class FlashcardArgs(BaseModel):
    title: Title
    cards: list[Flashcard] = Field(min_length=1, max_length=40)


class Step(BaseModel):
    id: text(40)
    text: text(140)
    kind: Literal["start", "step", "decision", "end"] = "step"


class Link(BaseModel):
    source: text(40) = Field(description="id of the step it leaves")
    target: text(40) = Field(description="id of the step it leads to")
    label: text(40, 0) = Field("", description="For decisions, e.g. Yes or No")


class FlowchartArgs(BaseModel):
    title: Title
    steps: list[Step] = Field(min_length=2, max_length=25)
    links: list[Link] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def check(self):
        ids = [s.id for s in self.steps]
        if len(set(ids)) != len(ids):
            raise ValueError("every step needs its own id")
        used = set()
        for link in self.links:
            if link.source not in ids or link.target not in ids:
                raise ValueError(f"no step for link {link.source} -> {link.target}")
            if link.source == link.target:
                raise ValueError(f"step {link.source} links to itself")
            used |= {link.source, link.target}
        if loose := [i for i in ids if i not in used]:
            raise ValueError(f"steps without a link: {', '.join(loose)}")
        return self


class Pair(BaseModel):
    term: text(60)
    clue: text(200) = Field(description="Its meaning, without using the term itself")


class GameArgs(BaseModel):
    kind: Literal["match", "guess"] = Field(
        description="match: join terms to clues. guess: type the term for a clue"
    )
    title: Title
    pairs: list[Pair] = Field(min_length=3, max_length=12)

    @model_validator(mode="after")
    def check(self):
        for values in ([p.term for p in self.pairs], [p.clue for p in self.pairs]):
            if len({v.casefold() for v in values}) != len(values):
                raise ValueError("every term and every clue must be different")
        return self


def _show(ctx, kind: str, args: BaseModel, **changes) -> str:
    # The id lets the browser keep someone's progress while the chat is redrawn.
    ctx.card({**args.model_dump(), **changes, "type": kind, "id": new_id()})
    return "It is on the user's screen now. Do not repeat its content."


async def make_quiz(ctx, a: QuizArgs) -> str:
    questions = [q.model_dump() for q in a.questions]
    for q in questions:
        # Models like to put the right answer first.
        if not re.search(r"\b(above|both)\b", " ".join(q["options"]), re.IGNORECASE):
            random.shuffle(q["options"])
    return _show(ctx, "quiz", a, questions=questions)


async def make_flashcards(ctx, a: FlashcardArgs) -> str:
    return _show(ctx, "flashcards", a)


async def make_flowchart(ctx, a: FlowchartArgs) -> str:
    return _show(ctx, "flowchart", a)


async def make_game(ctx, a: GameArgs) -> str:
    return _show(ctx, "game", a)


CARDS = {"quiz", "flashcards", "flowchart", "game"}
# What the user can pick in the Learn menu: the tool, and what to make by default.
MAKERS = {
    "quiz": ("make_quiz", "8 questions with 4 options, from easy to hard"),
    "flashcards": ("make_flashcards", "10 cards"),
    "flowchart": ("make_flowchart", "5 to 12 steps, with a start and an end"),
    "match": ("make_game", "kind match with 6 pairs"),
    "guess": ("make_game", "kind guess with 8 pairs, each term one or two words"),
}


def instructions(make: str) -> str:
    tool, default = MAKERS[make]
    return (
        f"The user opened the {make} maker. Call {tool} now and write nothing else. "
        "Take the topic, level, language and number from their message. If they do "
        f"not say, make {default}. Be accurate: check every fact and every answer. "
        "If there are document passages, use only what they say."
    )


def as_markdown(card: dict) -> str:
    """For downloaded chats."""
    lines = [f"### {card['title']}"]
    if card["type"] == "quiz":
        for i, q in enumerate(card["questions"], 1):
            lines.append(f"{i}. {q['question']}")
            lines += [f"   - {o}" for o in q["options"]]
            lines.append(f"   - **Answer: {q['answer']}** {q['explanation']}")
    elif card["type"] == "flashcards":
        lines += [f"- **{c['front']}** {c['back']}" for c in card["cards"]]
    elif card["type"] == "flowchart":
        names = {s["id"]: s["text"] for s in card["steps"]}
        for link in card["links"]:
            label = f" ({link['label']})" * bool(link["label"])
            lines.append(f"- {names[link['source']]} ->{label} {names[link['target']]}")
    else:
        lines += [f"- **{p['term']}** {p['clue']}" for p in card["pairs"]]
    return "\n".join(lines)
