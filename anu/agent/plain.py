"""Takes the long dash (U+2014) out of what Anu writes. Code is left as it is."""

import re

DASH = "\u2014"
CODE = re.compile(r"(```.*?(?:```|\Z)|`[^`\n]*`)", re.S)
RULES = [
    (re.compile(rf"(?<=\d)[ \t]*{DASH}[ \t]*(?=\d)"), "-"),  # 9-5
    (re.compile(rf"^([ \t]*){DASH}+[ \t]*", re.M), r"\1- "),  # starts a line
    (re.compile(rf"(?<=\|)[ \t]*{DASH}[ \t]*(?=\|)"), " - "),  # empty table cell
    (re.compile(rf"[ \t]*{DASH}+[ \t]*(?=[.,;:!?)\n]|$)"), ""),
    (re.compile(rf"[ \t]*{DASH}+[ \t]*"), ", "),
]


def no_dashes(text: str) -> str:
    if DASH not in text:
        return text
    parts = CODE.split(text)
    for i in range(0, len(parts), 2):  # the odd parts are code
        # A marker, so that a dash just before code is not seen as ending the text.
        more = "\0" if i + 1 < len(parts) else ""
        piece = parts[i] + more
        for pattern, replacement in RULES:
            piece = pattern.sub(replacement, piece)
        parts[i] = piece.removesuffix(more)
    return "".join(parts)


def settled(text: str) -> str:
    """While text arrives: holds back an end whose meaning the next words decide."""
    return no_dashes(text.rstrip(" \t" + DASH))


NEXT = "<next>"
# Models also close it with another <next>, or not at all.
FOLLOW_UP = re.compile(r"\s*<next>[ \t]*([^\n]{0,200}?)[ \t]*(?:<[/\\]?next>?)?\s*$")
ANUS_LINE = re.compile(r"\bcan i (help|assist)|\bmay i help", re.I)


def split_next(text: str, arriving: bool = False) -> tuple[str, str]:
    """The reply without its last line, and the follow-up that line suggests."""
    if found := FOLLOW_UP.search(text):
        idea = no_dashes(found[1]).strip(" \"'")[:120]
        # Sometimes a model writes what it would say itself.
        return text[: found.start()], "" if ANUS_LINE.search(idea) else idea
    if arriving:  # holds back a tag that is only half there
        for size in range(len(NEXT) - 1, 0, -1):
            if text.endswith(NEXT[:size]):
                return text[:-size], ""
    return text, ""


def clean_card(value):
    """The words on a quiz, chart or document. Web pages and programs stay as made."""
    if isinstance(value, str):
        return no_dashes(value)
    if isinstance(value, list):
        return [clean_card(v) for v in value]
    if isinstance(value, dict):
        if value.get("kind") in ("html", "code") or value.get("type") == "image":
            return value
        return {k: clean_card(v) for k, v in value.items()}
    return value
