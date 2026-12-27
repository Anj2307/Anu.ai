"""Flight booking in Duffel's test mode: real airline steps, no real ticket or money.

The model may only search. A booking happens when the user presses Confirm, and the
passengers' details go from that form to Duffel without passing through the model or
being stored here.
"""

import logging

import httpx
from pydantic import BaseModel, Field

from anu.core.db import FlightOffer, new_id
from anu.services.live import LiveError, check_dates, fetch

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


async def rupee_rate(services, currency: str) -> float:
    """Today's rate into rupees, or 0 if it cannot be had."""
    if currency == "INR":
        return 1.0
    try:
        data = await fetch(
            services,
            "https://api.frankfurter.dev/v1/latest",
            {"base": currency, "symbols": "INR"},
            3600,
            "Exchange rates",
        )
        return float(data["rates"]["INR"])
    except (LiveError, KeyError, TypeError, ValueError):
        return 0.0  # the airline's own currency is shown instead


def price(amount: str, currency: str, rate: float) -> str:
    charged = f"{amount} {currency}"
    if not rate or currency == "INR":
        return charged
    return f"about Rs {round(float(amount) * rate):,} (charged as {charged})"


class FlightArgs(BaseModel):
    origin: str = Field(
        min_length=2, max_length=60, description="City name as the user said it"
    )
    destination: str = Field(
        min_length=2, max_length=60, description="City name as the user said it"
    )
    date: str = Field(description="Travel date, YYYY-MM-DD")
    passengers: int = Field(1, ge=1, le=4, description="Adults travelling")


async def airport(settings, place: str) -> str:
    """The code for a city or airport. The user is never asked for codes."""
    place = place.strip()
    found = await duffel(
        settings, "GET", "/places/suggestions", params={"query": place}
    )
    found = [p for p in found if p.get("iata_code")]
    found.sort(key=lambda p: p.get("iata_country_code") != "IN")  # Indian ones first
    # By name before code: "GOA" means Goa, though as a code it is Genoa's.
    for p in found:
        names = (p.get("city_name"), p.get("name"))
        if place.lower() in (str(n or "").lower() for n in names):
            return p["iata_code"]
    if len(place) == 3 and place.isalpha():
        if any(p["iata_code"] == place.upper() for p in found) or place.isupper():
            return place.upper()
    if not found:
        raise FlightError(f"No airport was found for {place[:60]}.")
    return found[0]["iata_code"]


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
    origin = await airport(ctx.services.settings, a.origin)
    destination = await airport(ctx.services.settings, a.destination)
    body = {
        "slices": [
            {
                "origin": origin,
                "destination": destination,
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
    rate = await rupee_rate(ctx.services, rows[0].currency)
    return {
        "offers": [
            r.details | {"price": price(r.amount, r.currency, rate)} for r in rows
        ],
        "note": "Test mode. Nothing is booked. The user picks a flight on the card, "
        "types the passenger details there and presses Confirm. Do not ask for "
        "those details in the chat.",
    }
