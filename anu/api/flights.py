"""The Confirm button of a test flight booking."""

from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from anu.api.deps import Me, Svc, router
from anu.core.db import Audit, FlightOffer, now
from anu.core.limits import rate_limit
from anu.services import flights
from anu.services.flights import FlightError, Unsure

# A flight of one search in any of these states blocks booking another of them.
TAKEN = ("booking", "booked", "unknown")


class Passenger(BaseModel):
    title: Literal["mr", "ms", "mrs", "miss", "dr"]
    given_name: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z .'-]+$")
    family_name: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z .'-]+$")
    gender: Literal["m", "f"]
    born_on: date
    email: str = Field(max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone_number: str = Field(pattern=r"^\+[1-9]\d{7,14}$")


class Booking(BaseModel):
    passengers: list[Passenger] = Field(min_length=1, max_length=4)
    amount: str = Field(max_length=20)  # the price the user saw and agreed to
    currency: str = Field(max_length=3)


def offer_dict(row: FlightOffer, rate: float) -> dict:
    keys = ("id", "passengers", "amount", "currency", "status", "reference")
    rupees = round(float(row.amount) * rate) if rate else None
    return {k: getattr(row, k) for k in keys} | row.details | {"rupees": rupees}


@router.get("/flights/{search_id}")
async def list_offers(search_id: str, user: Me, svc: Svc):
    async with svc.db.read() as s:
        rows = await s.scalars(
            select(FlightOffer).where(
                FlightOffer.search_id == search_id, FlightOffer.user_id == user.id
            )
        )
        rows = sorted(rows, key=lambda r: float(r.amount))
    if not rows:
        raise HTTPException(404, "This search is no longer there.")
    rate = await flights.rupee_rate(svc, rows[0].currency)
    return {"offers": [offer_dict(r, rate) for r in rows]}


async def mark(svc, offer_row: str, **values):
    async with svc.db.write() as s:
        await s.execute(
            update(FlightOffer).where(FlightOffer.id == offer_row).values(**values)
        )


@router.post("/flights/offers/{offer_row}/book")
async def book(offer_row: str, body: Booking, user: Me, svc: Svc):
    if not flights.enabled(svc.settings):
        raise HTTPException(503, "Flight booking is not set up.")
    await rate_limit(svc.cache, "book", user.id, 10, 600)
    # Claimed in one write, so two presses or two tabs cannot both book.
    async with svc.db.write() as s:
        row = await s.get(FlightOffer, offer_row)
        if row is None or row.user_id != user.id:
            raise HTTPException(404, "Flight not found.")
        same = select(FlightOffer.id).where(
            FlightOffer.search_id == row.search_id, FlightOffer.status.in_(TAKEN)
        )
        if await s.scalar(same.limit(1)):
            raise HTTPException(409, "This trip is already booked or being booked.")
        if len(body.passengers) != row.passengers:
            raise HTTPException(400, f"Give details for {row.passengers} passenger(s).")
        today = date.today()
        if any((today - p.born_on).days < 12 * 365 for p in body.passengers):
            raise HTTPException(400, "This search was for adults aged 12 or over.")
        row.status = "booking"

    ordering = False
    try:
        offer = await flights.duffel(svc.settings, "GET", f"/air/offers/{row.offer_id}")
        price = (offer["total_amount"], offer["total_currency"])
        if price != (body.amount, body.currency):
            await mark(
                svc, row.id, status="offered", amount=price[0], currency=price[1]
            )
            rate = await flights.rupee_rate(svc, price[1])
            raise HTTPException(
                409,
                f"The price is now {flights.price(*price, rate)}. "
                "Check it and confirm again.",
            )
        people = [
            details.model_dump(mode="json") | {"id": seat["id"]}
            for details, seat in zip(body.passengers, offer["passengers"], strict=True)
        ]
        payment = {"type": "balance", "amount": price[0], "currency": price[1]}
        ordering = True
        order = await flights.duffel(
            svc.settings,
            "POST",
            "/air/orders",
            json={
                "data": {
                    "type": "instant",
                    "selected_offers": [row.offer_id],
                    "payments": [payment],
                    "passengers": people,
                }
            },
        )
        reference = str(order["booking_reference"])
    except HTTPException:
        raise
    except FlightError as exc:
        # Before the order, or a clear refusal of it, nothing was booked.
        unsure = ordering and isinstance(exc, Unsure)
        await mark(svc, row.id, status="unknown" if unsure else "offered")
        if unsure:
            raise HTTPException(
                502,
                "It is not clear whether this was booked. Check your Duffel "
                "dashboard before trying again.",
            )
        raise HTTPException(400, str(exc))
    except BaseException:
        await mark(svc, row.id, status="unknown" if ordering else "offered")
        raise
    async with svc.db.write() as s:
        await s.execute(
            update(FlightOffer)
            .where(FlightOffer.id == row.id)
            .values(status="booked", reference=reference, updated_at=now())
        )
        s.add(
            Audit(
                user_id=user.id,
                action="flight_booked",
                data={"reference": reference, "amount": price[0], "test": True},
            )
        )
    return {"reference": reference}
