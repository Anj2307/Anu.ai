"""Keeps private details away from the model.

Phone numbers, emails, card, Aadhaar and PAN numbers and keys are replaced by
stand-ins such as [PHONE_1] before a request leaves this computer, and put back in
what the model writes. The model can still use them, for example in a letter,
without its provider ever seeing them.

It covers text sent to the model. Pictures are not covered, and neither is what a
tool sends on, such as the words of a web search.
"""

import re
from contextvars import ContextVar

from langchain_core.messages import AIMessage, AIMessageChunk

from anu.core.tracing import AADHAAR, CARD, EMAIL, KEY, PAN, PHONE, is_card

# In this order, as a card number also contains what looks like a phone number.
KINDS = [
    ("KEY", KEY, "key"),
    ("EMAIL", EMAIL, "email address"),
    ("CARD", CARD, "card number"),
    ("AADHAAR", AADHAAR, "Aadhaar number"),
    ("PAN", PAN, "PAN"),
    ("PHONE", PHONE, "phone number"),
]
NAMES = {kind: name for kind, _, name in KINDS}
# Some models escape the underscore, as Markdown allows.
STAND_IN = re.compile(rf"\[({'|'.join(NAMES)})\\*_(\d+)\]")
UNFINISHED = re.compile(r"\[[A-Z]{0,8}(?:\\*_?\d{0,4})?$")
HINT = (
    "\n\nMarks such as [PHONE_1] stand for private details that the user sees in "
    "full. Write them exactly as they are, and never say they are hidden or missing."
)

# The shield of the run that is going on, or None when the user switched it off.
SHIELD: ContextVar = ContextVar("privacy_shield", default=None)


class Shield:
    def __init__(self):
        self._marks: dict[str, str] = {}  # value -> stand-in
        self._values: dict[str, str] = {}  # stand-in -> value

    def _mark(self, kind: str, value: str) -> str:
        if value not in self._marks:
            number = sum(m.startswith(f"[{kind}_") for m in self._values) + 1
            mark = f"[{kind}_{number}]"
            self._marks[value], self._values[mark] = mark, value
        return self._marks[value]

    def hide(self, value):
        """Text, or the arguments of a tool call."""
        if isinstance(value, dict):
            return {k: self.hide(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.hide(v) for v in value]
        if not isinstance(value, str):
            return value
        for kind, pattern, _ in KINDS:

            def swap(found, kind=kind):
                if kind == "CARD" and not is_card(found[0]):
                    return found[0]
                plain = found[0].rstrip(".-")  # the full stop after an address
                return self._mark(kind, plain) + found[0][len(plain) :]

            value = pattern.sub(swap, value)
        return value

    def restore(self, text: str) -> str:
        def swap(found):
            return self._values.get(f"[{found[1]}_{found[2]}]", found[0])

        return STAND_IN.sub(swap, text)

    def hide_messages(self, messages: list) -> list:
        out = []
        for m in messages:
            changes = {}
            if isinstance(m.content, str):
                # The unchanging start of the prompt keeps its own length.
                stable = m.additional_kwargs.get("stable") or 0
                start = self.hide(m.content[:stable])
                changes["content"] = start + self.hide(m.content[stable:])
                if stable:
                    kept = {**m.additional_kwargs, "stable": len(start)}
                    changes["additional_kwargs"] = kept
            else:
                changes["content"] = [
                    {**p, "text": self.hide(p["text"])} if p.get("text") else p
                    for p in m.content
                ]
            if isinstance(m, AIMessage) and m.tool_calls:
                changes["tool_calls"] = [
                    {**c, "args": self.hide(c["args"])} for c in m.tool_calls
                ]
            out.append(m.model_copy(update=changes))
        if self._values and out and out[0].type == "system":
            if isinstance(out[0].content, str):
                whole = {"content": out[0].content + HINT}
                out[0] = out[0].model_copy(update=whole)
        return out

    def summary(self) -> list[str]:
        """For the user, such as ["2 phone numbers"]."""
        kinds = [mark[1:].rsplit("_", 1)[0] for mark in self._values]
        out = []
        for kind, name in NAMES.items():
            if count := kinds.count(kind):
                ending = "" if count == 1 else "es" if name.endswith("s") else "s"
                out.append(f"{count} {name}{ending}")
        return out


class Restorer:
    """Puts the details back while a reply arrives in pieces."""

    def __init__(self, shield: Shield):
        self.shield = shield
        self._held: dict = {}  # an end that may be half a stand-in
        self._last = None

    def _feed(self, where, text: str) -> str:
        text = self.shield.restore(self._held.pop(where, "") + text)
        if half := UNFINISHED.search(text):
            self._held[where] = half[0]
            text = text[: half.start()]
        return text

    def chunk(self, chunk: AIMessageChunk) -> AIMessageChunk:
        self._last = chunk
        changes = {}
        if isinstance(chunk.content, str) and chunk.content:
            changes["content"] = self._feed("text", chunk.content)
        if thought := chunk.additional_kwargs.get("reasoning_content"):
            kept = {"reasoning_content": self._feed("thought", thought)}
            changes["additional_kwargs"] = {**chunk.additional_kwargs, **kept}
        if chunk.tool_call_chunks:
            changes["tool_call_chunks"] = [
                {**c, "args": self._feed(("call", c["index"]), c["args"] or "")}
                for c in chunk.tool_call_chunks
            ]
        return self._made(chunk, changes) if changes else chunk

    @staticmethod
    def _made(chunk, changes) -> AIMessageChunk:
        # Built anew, so that the parsed tool calls follow from the restored text.
        fields = chunk.model_dump(exclude={"type", "tool_calls", "invalid_tool_calls"})
        return AIMessageChunk(**{**fields, **changes})

    def rest(self) -> AIMessageChunk | None:
        """What was held back in case more followed."""
        if not self._held:
            return None
        calls = [
            {"index": k[1], "args": v, "name": None, "id": None}
            for k, v in self._held.items()
            if isinstance(k, tuple)
        ]
        return AIMessageChunk(
            content=self._held.get("text", ""), tool_call_chunks=calls, id=self._last.id
        )
