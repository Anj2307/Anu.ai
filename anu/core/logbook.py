"""Keeps the latest warnings in memory, for the admin page. Nothing is written out."""

import logging
from collections import deque

from anu.core.tracing import mask


class Logbook(logging.Handler):
    def __init__(self, size: int = 100):
        super().__init__(logging.WARNING)
        self.lines: deque = deque(maxlen=size)

    def emit(self, record: logging.LogRecord):
        try:
            # Keys, card numbers, emails and phone numbers are masked.
            text = mask(record.getMessage())[:400]
            where = record.name.removeprefix("anu.")
            self.lines.appendleft(
                {
                    "at": record.created,
                    "level": record.levelname,
                    "where": where,
                    "text": text,
                }
            )
        except Exception:
            self.handleError(record)


BOOK = Logbook()


def install() -> None:
    logger = logging.getLogger("anu")
    if BOOK not in logger.handlers:
        logger.addHandler(BOOK)
