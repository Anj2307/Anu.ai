"""A look for Anu from the user's own words. The model picks a mood in a few colours;
every other colour is worked out here, so that text can always be read.

web/js/seasons.js shows it. Nothing changes until the user presses the button.
"""

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from anu.core.db import new_id
from anu.services.study import text as words

WHITE, BLACK = "#ffffff", "#000000"


def _hex(value: str) -> str:
    value = value.strip().lower().lstrip("#")
    if re.fullmatch(r"[0-9a-f]{3}", value):
        value = "".join(c * 2 for c in value)
    if not re.fullmatch(r"[0-9a-f]{6}", value):
        raise ValueError("write colours as #rrggbb")
    return f"#{value}"


Colour = Annotated[str, AfterValidator(_hex)]


class ThemeArgs(BaseModel):
    name: words(40) = Field(description="Two or three words, such as Moonlit Sea")
    mode: Literal["light", "dark"]
    background: Colour = Field(description="#rrggbb, very light or very dark")
    accent: Colour = Field(description="#rrggbb, for buttons and links")
    glow: Colour = Field(description="#rrggbb, soft light at the top")
    second_glow: Colour = Field(description="#rrggbb, soft light at the bottom")
    piece: Literal[
        "none",
        "dot",
        "flake",
        "petal",
        "leaf",
        "rain",
        "glow",
        "bubble",
        "star",
        "heart",
        "confetti",
    ] = Field("none", description="What moves on the home page")
    piece_colour: Colour = WHITE
    move: Literal["fall", "rise", "twinkle"] = "fall"
    amount: Literal["few", "some", "many"] = "some"
    speed: Literal["slow", "medium", "fast"] = "slow"


def light(colour: str) -> float:
    """How bright a colour is to the eye, 0 to 1 (WCAG)."""
    parts = [x / 255 for x in bytes.fromhex(colour[1:])]
    r, g, b = (
        x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in parts
    )
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def blend(a: str, b: str, share: float) -> str:
    pairs = zip(bytes.fromhex(a[1:]), bytes.fromhex(b[1:]))
    return "#" + bytes(round(x + (y - x) * share) for x, y in pairs).hex()


def readable(colour: str, grounds: list[str], least: float, toward: str) -> str:
    """The colour, moved only as far as needed to be seen on all grounds."""
    for step in range(21):
        moved = blend(colour, toward, step / 20)
        if min(contrast(moved, g) for g in grounds) >= least:
            break
    return moved


def colours(a: ThemeArgs) -> dict[str, str]:
    dark = a.mode == "dark"
    far = WHITE if dark else BLACK  # the side text is on
    bg = a.background
    for _ in range(20):
        if light(bg) <= 0.03 if dark else light(bg) >= 0.8:
            break
        bg = blend(bg, BLACK if dark else WHITE, 0.2)
    side = blend(bg, BLACK, 0.25) if dark else blend(bg, a.accent, 0.06)
    raised = blend(bg, WHITE, 0.06 if dark else 0.75)
    bubble = blend(bg, a.accent, 0.16)
    grounds = [bg, side, raised, bubble]
    ink = readable(blend(bg, far, 0.88), grounds, 9, far)
    brand = readable(a.accent, grounds, 4.5, far)
    on_brand = max((WHITE, "#10151a"), key=lambda c: contrast(c, brand))
    away = BLACK if on_brand == WHITE else WHITE
    return {
        "bg": bg,
        "side": side,
        "raised": raised,
        "hover": blend(bg, ink, 0.1),
        "ink": ink,
        "soft": readable(blend(ink, bg, 0.4), grounds, 4.5, far),
        "line": blend(bg, ink, 0.15),
        "brand": brand,
        "brand-2": blend(brand, away, 0.15),
        "on-brand": on_brand,
        "bubble": bubble,
        "glow-a": a.glow,
        "glow-b": a.second_glow,
        "piece": readable(a.piece_colour, [bg], 1.5, far),
    }


async def make_theme(ctx, a: ThemeArgs) -> str:
    ctx.card(
        {
            "type": "theme",
            "id": new_id(),
            "title": a.name,
            "dark": a.mode == "dark",
            "colours": colours(a),
            "piece": a.piece,
            "move": a.move,
            "amount": a.amount,
            "speed": a.speed,
        }
    )
    return (
        "A preview of the look is on the user's screen. It is not in use yet: they "
        'press "Use this look". Do not describe it.'
    )


def as_markdown(card: dict) -> str:
    return f"### {card['title']}\n\nA look for Anu"
