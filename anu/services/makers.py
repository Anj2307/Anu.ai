"""Everything the user can pick to make in the Learn and Create menus."""

from anu import prompts
from anu.services import create, slides, study, themes

CARDS = study.CARDS | create.CARDS | {"slides", "theme"}
MAKERS = {
    **study.MAKERS,
    **create.MAKERS,
    "slides": "make_slides",
    "theme": "make_theme",
}
# What the choice in the menu already decides, whatever the model says.
FIXED = {"match": {"kind": "match"}, "guess": {"kind": "guess"}, **create.FIXED}


def instructions(make: str) -> str:
    care = "care_learn" if make in study.MAKERS else "care_create"
    return prompts.load(
        "makers/instructions",
        make=make,
        tool=MAKERS[make],
        default=prompts.load(f"makers/{make}"),
        care=prompts.load(f"makers/{care}"),
    )


def as_markdown(card: dict) -> str:
    """For downloaded chats."""
    kind = {"slides": slides, "theme": themes}.get(card["type"])
    kind = kind or (study if card["type"] in study.CARDS else create)
    return kind.as_markdown(card)


def shareable(card: dict) -> dict:
    """A card as others may see it. Files stay private, so it loses its photo."""
    return {**card, "file": ""} if "file" in card else card
