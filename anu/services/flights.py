"""Flight booking in Duffel's test mode: real airline steps, no real ticket or money.

The model may only search. A booking happens when the user presses Confirm, and the
passengers' details go from that form to Duffel without passing through the model or
being stored here.
"""

import logging

import httpx
from pydantic import BaseModel, Field

from anu.core.db import FlightOffer, new_id
from anu.services.live import LiveError, check_dates

log = logging.getLogger(__name__)
API = "https://api.duffel.com"


class FlightError(LiveError):
    pass


class Unsure(FlightError):
    """No clear answer, so an order may or may not have been made."""


def enabled(settings) -> bool:
    """Only a test token is accepted, so no setting can spend real money."""
    return settings.duffel_api_key.startswith("duffel_test_")


async def duffel(settings, method: str, path: str, **kw) -> dict:
    headers = {
        "Authorization": f"Bearer {settings.duffel_api_key}",
        "Duffel-Version": "v2",
        "Accept": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=60, headers=headers) as http:
            reply = await http.request(method, API + path, **kw)
        if reply.status_code >= 500:
            raise Unsure("The airline service is not answering.")
        data = reply.json()
        if reply.status_code >= 400:
            message = str(data["errors"][0].get("message") or "Request refused.")
            log.warning("Duffel refused: %s %s", reply.status_code, message[:200])
            raise FlightError(message[:200])
        return data["data"]
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
        log.warning("Duffel request failed: %s", type(exc).__name__)
        raise Unsure("The airline service cannot be reached.")


class FlightArgs(BaseModel):
    origin: str = Field(pattern="^[A-Za-z]{3}$", description="Airport code, like DEL")
    destination: str = Field(
        pattern="^[A-Za-z]{3}$", description="Airport code, like BOM"
    )
    date: str = Field(description="Travel date, YYYY-MM-DD")
    passengers: int = Field(1, ge=1, le=4, description="Adults travelling")


def summary(offer: dict) -> dict:
    [journey] = offer["slices"]
    legs = journey["segments"]
    return {
        "airline": str(offer["owner"]["name"])[:80],
        "from": legs[0]["origin"]["iata_code"],
        "to": legs[-1]["destination"]["iata_code"],
        "departs": legs[0]["departing_at"],
        "arrives": legs[-1]["arriving_at"],
        "stops": len(legs) - 1,
    }


async def search_flights(ctx, a: FlightArgs):
    check_dates(a.date)
    body = {
        "slices": [
            {
                "origin": a.origin.upper(),
                "destination": a.destination.upper(),
                "departure_date": a.date,
            }
        ],
        "passengers": [{"type": "adult"}] * a.passengers,
        "cabin_class": "economy",
    }
    data = await duffel(
        ctx.services.settings,
        "POST",
        "/air/offer_requests",
        params={"return_offers": "true"},
        json={"data": body},
    )
    offers = sorted(data.get("offers", []), key=lambda o: float(o["total_amount"]))[:5]
    if not offers:
        return "No flights were found for this route and date."
    search = new_id()
    rows = [
        FlightOffer(
            search_id=search,
            user_id=ctx.user.id,
            conversation_id=ctx.conversation_id,
            offer_id=o["id"],
            passengers=a.passengers,
            amount=o["total_amount"],
            currency=o["total_currency"],
            details=summary(o),
        )
        for o in offers
    ]
    async with ctx.services.db.write() as s:
        s.add_all(rows)
    ctx.card({"type": "flights", "search": search})
    return {
        "offers": [r.details | {"price": f"{r.amount} {r.currency}"} for r in rows],
        "note": "Test mode. Nothing is booked. The user picks a flight on the card, "
        "types the passenger details there and presses Confirm. Do not ask for "
        "those details in the chat.",
    }
