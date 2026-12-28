"""Flashcards that come back on the right day."""

from sqlalchemy import update

from anu.api.review import WAITS, after
from anu.core.db import ReviewCard, now

DECK = {
    "title": "Capitals",
    "cards": [{"front": "France", "back": "Paris"}, {"front": "Peru", "back": "Lima"}],
}


def test_waits_grow_and_a_forgotten_card_starts_again():
    step, last = 0, 0
    for days in WAITS:
        step, due = after(step, "good")
        assert days - 1 <= (due - now()) / 86400 <= days
        assert due > last
        last = due
    assert after(step, "good")[0] == len(WAITS)  # stays at the longest wait
    assert after(0, "easy")[0] == 2
    step, due = after(5, "again")
    assert step == 0 and due - now() < 700


async def test_adding_answering_and_removing(app, client, other):
    first = (await client.post("/api/review", json=DECK)).json()
    assert first == {"added": 2, "already": 0}
    assert (await client.post("/api/review", json=DECK)).json()["added"] == 0
    found = (await client.get("/api/review")).json()
    assert found["due"] == found["total"] == 2
    assert found["decks"] == [{"title": "Capitals", "cards": 2}]
    card = found["cards"][0]["id"]

    path, good = f"/api/review/{card}", {"answer": "good"}
    assert (await other.post(path, json=good)).status_code == 404
    assert (await other.get("/api/review")).json()["total"] == 0
    for _ in range(2):  # the second click changes nothing
        assert (await client.post(path, json=good)).status_code == 200
    async with app.state.services.db.read() as s:
        assert (await s.get(ReviewCard, card)).step == 1
    found = (await client.get("/api/review")).json()
    assert found["due"] == 1 and found["next_at"] > now()

    async with app.state.services.db.write() as s:  # the day has come
        await s.execute(update(ReviewCard).values(due_at=now() - 1))
    assert (await client.get("/api/review")).json()["due"] == 2

    name = {"title": "Capitals"}
    assert (await other.post("/api/review-remove", json=name)).json()["removed"] == 0
    assert (await client.post("/api/review-remove", json=name)).json()["removed"] == 2
