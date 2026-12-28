"""Daily review: flashcards that come back just before they are forgotten.

Each time a card is known, it waits longer. A card that was forgotten starts again.
No model is involved, so this costs no tokens.
"""

from datetime import datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update

from anu.api.deps import Me, Svc, router
from anu.commerce.orders import IST
from anu.core.db import ReviewCard, now
from anu.services.study import Flashcard, Title

WAITS = (1, 3, 7, 16, 35, 75, 150)  # days
AGAIN = 600  # seconds
MOST = 3000


def due_in(days: int) -> float:
    """The start of that day, so a card learned at night is ready in the morning."""
    today = datetime.fromtimestamp(now(), IST).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return (today + timedelta(days=days)).timestamp()


def after(step: int, answer: str) -> tuple[int, float]:
    """The new step of a card and when it comes back."""
    if answer == "again":
        return 0, now() + AGAIN
    step = min(step + (2 if answer == "easy" else 1), len(WAITS))
    return step, due_in(WAITS[step - 1])


class Deck(BaseModel):
    title: Title
    cards: list[Flashcard] = Field(min_length=1, max_length=40)


@router.post("/review")
async def add_cards(body: Deck, user: Me, svc: Svc):
    async with svc.db.write() as s:
        rows = await s.scalars(
            select(ReviewCard.front).where(ReviewCard.user_id == user.id)
        )
        known = set(rows)
        fresh = {c.front: c for c in body.cards if c.front not in known}
        if len(known) + len(fresh) > MOST:
            raise HTTPException(400, f"Daily review holds up to {MOST} cards.")
        for card in fresh.values():
            s.add(
                ReviewCard(
                    user_id=user.id, deck=body.title, front=card.front, back=card.back
                )
            )
    return {"added": len(fresh), "already": len(body.cards) - len(fresh)}


@router.get("/review")
async def due_cards(user: Me, svc: Svc):
    mine = ReviewCard.user_id == user.id
    async with svc.db.read() as s:
        rows = await s.scalars(
            select(ReviewCard)
            .where(mine, ReviewCard.due_at <= now())
            .order_by(ReviewCard.due_at)
            .limit(50)
        )
        cards = [
            {"id": c.id, "deck": c.deck, "front": c.front, "back": c.back}
            | {
                "waits": {
                    a: round((after(c.step, a)[1] - now()) / 86400)
                    for a in ("good", "easy")
                }
            }
            for c in rows
        ]
        due = await s.scalar(
            select(func.count()).where(mine, ReviewCard.due_at <= now())
        )
        total = await s.scalar(select(func.count()).where(mine))
        upcoming = await s.scalar(
            select(func.min(ReviewCard.due_at)).where(mine, ReviewCard.due_at > now())
        )
        decks = await s.execute(
            select(ReviewCard.deck, func.count())
            .where(mine)
            .group_by(ReviewCard.deck)
            .order_by(ReviewCard.deck)
        )
        decks = [{"title": title, "cards": count} for title, count in decks]
    return {
        "cards": cards,
        "due": due,
        "total": total,
        "next_at": upcoming,
        "decks": decks,
    }


class Answer(BaseModel):
    answer: Literal["again", "good", "easy"]


@router.post("/review/{card_id}")
async def answer_card(card_id: str, body: Answer, user: Me, svc: Svc):
    async with svc.db.write() as s:
        card = await s.get(ReviewCard, card_id)
        if card is None or card.user_id != user.id:
            raise HTTPException(404, "Card not found.")
        if card.due_at <= now():  # a double click must not count twice
            step, due = after(card.step, body.answer)
            await s.execute(
                update(ReviewCard)
                .where(ReviewCard.id == card_id)
                .values(step=step, due_at=due)
            )
    return {"ok": True}


class DeckName(BaseModel):
    title: Title


@router.post("/review-remove")
async def remove_deck(body: DeckName, user: Me, svc: Svc):
    async with svc.db.write() as s:
        gone = await s.execute(
            delete(ReviewCard).where(
                ReviewCard.user_id == user.id, ReviewCard.deck == body.title
            )
        )
    return {"removed": gone.rowcount}
