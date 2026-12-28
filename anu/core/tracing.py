"""Optional LangSmith tracing: a record of every model call, tool call and error.

It is on only when LANGSMITH_API_KEY is set. Chats are then sent to LangSmith, unless
LANGSMITH_HIDE_CONTENT is true: then only timings, names and errors are.
"""

import logging
import re

from langsmith import Client
from langsmith.run_helpers import tracing_context

log = logging.getLogger(__name__)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<![\w.])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?![\w.])")
KEY = re.compile(
    r"\b(?:sk|lsv2|tvly|duffel_test|duffel_live|ghp|gho)[-_][\w-]{16,}|"
    r"(?<=Bearer )[\w.~+/-]{16,}=*"
)
CARD = re.compile(r"(?<![\w.])\d(?:[ -]?\d){12,18}(?![\w.])")
AADHAAR = re.compile(r"(?<![\w.])[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?![\w.])")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")


def is_card(number: str) -> bool:
    """Whether it passes the check every payment card number passes (Luhn)."""
    digits = [int(c) for c in number if c.isdigit()][::-1]
    total = sum(digits[::2]) + sum(sum(divmod(d * 2, 10)) for d in digits[1::2])
    return total % 10 == 0


def _card(found: re.Match) -> str:
    return "[card]" if is_card(found[0]) else found[0]


def mask(text: str) -> str:
    text = EMAIL.sub("[email]", KEY.sub("[key]", text))
    text = AADHAAR.sub("[aadhaar]", CARD.sub(_card, text))
    return PHONE.sub("[phone]", PAN.sub("[pan]", text))


def clean(value):
    """Removes images, keys, card and identity numbers, emails and phone numbers."""
    if isinstance(value, str):
        if value.startswith("data:"):
            return "[file]"
        return mask(value)
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if hasattr(value, "model_dump"):  # chat messages
        return clean(value.model_dump())
    return value


class Tracing:
    def __init__(self, settings):
        self.project = settings.langsmith_project
        self.client = None
        self._warned = False
        if settings.langsmith_api_key:
            hide = settings.langsmith_hide_content
            self.client = Client(
                api_url=settings.langsmith_endpoint,
                api_key=settings.langsmith_api_key,
                hide_inputs=hide or clean,
                hide_outputs=hide or clean,
                tracing_error_callback=self._failed,
            )
            log.info("LangSmith tracing is on, project %s", self.project)
        else:
            log.info("LangSmith tracing is off: LANGSMITH_API_KEY is empty")

    def on(self):
        """Traces what runs inside. Without a key, nothing is ever sent."""
        if self.client is None:
            return tracing_context(enabled=False)
        return tracing_context(
            enabled=True, client=self.client, project_name=self.project
        )

    def _failed(self, exc: Exception):
        if not self._warned:
            self._warned = True
            hint = ""
            if re.search(r"\b40[13]\b|Unauthorized|Forbidden", f"{exc!r}"):
                hint = (
                    ". Check LANGSMITH_API_KEY, and LANGSMITH_ENDPOINT if your "
                    "account is not on the US server"
                )
            log.warning(
                "LangSmith did not accept a trace: %s%s", type(exc).__name__, hint
            )

    def close(self):
        if self.client is not None:
            self.client.flush(timeout=5)
