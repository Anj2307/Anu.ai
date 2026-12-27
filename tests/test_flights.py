"""Test flight booking against a stand-in for Duffel."""

import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest

from anu.commerce.orders import today
from anu.services import flights
from tests.conftest import new_chat, say, signed_in

SOON = (today() + timedelta(days=20)).isoformat()
PERSON = {
    "title": "ms",
    "given_name": "Asha",
    "family_name": "Rao",
    "gender": "f",
    "born_on": "1995-04-12",
    "email": "asha@example.com",
    "phone_number": "+919876543210",
}


def place(code, city, country="IN"):
    return {"iata_code": code, "city_name": city, "iata_country_code": country}


# What Duffel really answers: "goa" finds Genoa before Goa.
PLACES = {
    "goa": [place("GOA", "Genoa", "IT"), place("GOI", "Goa")],
    "delhi": [place("YWJ", "Deline", "CA"), place("DEL", "New Delhi")],
    "mumbai": [place("NMI", "Navi Mumbai"), place("BOM", "Mumbai")],
}


def offer(offer_id="off_1", amount="120.00"):
    leg = {
        "origin": {"iata_code": "DEL"},
        "destination": {"iata_code": "BOM"},
        "departing_at": f"{SOON}T06:00:00",
        "arriving_at": f"{SOON}T08:10:00",
    }
    return {
        "id": offer_id,
        "total_amount": amount,
        "total_currency": "GBP",
        "owner": {"name": "Duffel Airways"},
        "slices": [{"segments": [leg]}],
        "passengers": [{"id": "pas_1", "type": "adult"}],
    }


@pytest.fixture
def duffel(monkeypatch, settings):
    settings.duffel_api_key = "duffel_test_secret"
    fake = SimpleNamespace(sent=[], price="120.00", order=201)

    def handle(request):
        fake.sent.append(request)
        path = request.url.path
        if path == "/places/suggestions":
            asked = request.url.params["query"].lower()
            return httpx.Response(200, json={"data": PLACES.get(asked, [])})
        if path == "/air/offer_requests":
            offers = [offer("off_2", "300.00"), offer("off_1")]
            return httpx.Response(201, json={"data": {"offers": offers}})
        if path.startswith("/air/offers/"):
            return httpx.Response(200, json={"data": offer(amount=fake.price)})
        if fake.order == "timeout":
            raise httpx.ReadTimeout("slow")
        if fake.order >= 400:
            error = {"errors": [{"message": "Offer is no longer available."}]}
            return httpx.Response(fake.order, json=error)
        return httpx.Response(201, json={"data": {"booking_reference": "RZPNX8"}})

    real = httpx.AsyncClient

    def client(**kw):
        return real(transport=httpx.MockTransport(handle), **kw)

    stand_in = SimpleNamespace(AsyncClient=client, HTTPError=httpx.HTTPError)
    monkeypatch.setattr(flights, "httpx", stand_in)

    async def rates(services, url, params, seconds, name):
        return {"rates": {"INR": 100.0}}

    monkeypatch.setattr(flights, "fetch", rates)
    return fake


def ordered(fake) -> bool:
    return any(r.url.path == "/air/orders" for r in fake.sent)


async def searched(client, llm) -> tuple[str, list]:
    args = {"origin": "DEL", "destination": "BOM", "date": SOON}
    llm.script = [[("search_flights", args)], "Pick one on the card"]
    events = await say(client, await new_chat(client), "Book me a flight")
    [card] = [e["card"] for e in events if e["type"] == "card"]
    found = (await client.get(f"/api/flights/{card['search']}")).json()["offers"]
    return card["search"], found


async def book(client, row, **changes):
    body = {"passengers": [PERSON], "amount": row["amount"], "currency": "GBP"}
    url = f"/api/flights/offers/{row['id']}/book"
    return await client.post(url, json=body | changes)


async def test_search_then_confirm_books_once(app, client, llm, duffel):
    search, [cheap, dear] = await searched(client, llm)
    assert (cheap["amount"], dear["amount"]) == ("120.00", "300.00")
    assert cheap["status"] == "offered" and cheap["airline"] == "Duffel Airways"
    assert (cheap["rupees"], dear["rupees"]) == (12000, 30000)
    assert "about Rs 12,000" in llm.seen[-1][-1].content
    assert not ordered(duffel)  # searching orders nothing

    reply = await book(client, cheap)
    assert reply.json() == {"reference": "RZPNX8"}
    order = json.loads(duffel.sent[-1].content)["data"]
    assert order["passengers"] == [PERSON | {"id": "pas_1"}]
    assert order["payments"][0] == {
        "type": "balance",
        "amount": "120.00",
        "currency": "GBP",
    }
    assert (await book(client, cheap)).status_code == 409
    assert (await book(client, dear)).status_code == 409  # one per search
    again = (await client.get(f"/api/flights/{search}")).json()["offers"]
    assert again[0]["status"] == "booked" and again[0]["reference"] == "RZPNX8"
    # The passenger's details never reach the model.
    assert "Asha" not in str(llm.seen) and "9876543210" not in str(llm.seen)


async def test_a_changed_price_needs_a_new_confirm(client, llm, duffel):
    search, [cheap, _] = await searched(client, llm)
    duffel.price = "150.00"
    reply = await book(client, cheap)
    assert reply.status_code == 409 and "150.00" in reply.json()["detail"]
    assert not any(r.url.path == "/air/orders" for r in duffel.sent)
    [now, _] = (await client.get(f"/api/flights/{search}")).json()["offers"]
    assert now["amount"] == "150.00" and now["status"] == "offered"
    assert (await book(client, now)).status_code == 200


async def test_a_refusal_can_be_retried(client, llm, duffel):
    _, [cheap, _] = await searched(client, llm)
    duffel.order = 422
    reply = await book(client, cheap)
    assert reply.status_code == 400 and "no longer" in reply.json()["detail"]
    duffel.order = 201
    assert (await book(client, cheap)).status_code == 200


@pytest.mark.parametrize("answer", ["timeout", 500])
async def test_no_clear_answer_blocks_a_second_order(client, llm, duffel, answer):
    search, [cheap, dear] = await searched(client, llm)
    duffel.order = answer
    assert (await book(client, cheap)).status_code == 502
    duffel.order = 201
    assert (await book(client, dear)).status_code == 409
    [first, _] = (await client.get(f"/api/flights/{search}")).json()["offers"]
    assert first["status"] == "unknown"


async def test_only_the_owner_can_see_or_book(app, client, llm, duffel):
    search, [cheap, _] = await searched(client, llm)
    async with signed_in(app, "other@example.com") as other:
        assert (await other.get(f"/api/flights/{search}")).status_code == 404
        assert (await book(other, cheap)).status_code == 404


async def test_bad_details_are_refused(client, llm, duffel):
    _, [cheap, _] = await searched(client, llm)
    child = PERSON | {"born_on": today().isoformat()}
    assert (await book(client, cheap, passengers=[child])).status_code == 400
    assert (await book(client, cheap, passengers=[PERSON] * 2)).status_code == 400
    phone = PERSON | {"phone_number": "12345"}
    assert (await book(client, cheap, passengers=[phone])).status_code == 422
    assert not ordered(duffel)


async def test_a_live_token_is_never_used(client, llm, duffel, settings):
    _, [cheap, _] = await searched(client, llm)
    settings.duffel_api_key = "duffel_live_secret"
    await say(client, await new_chat(client))
    assert "search_flights" not in llm.tools[-1]
    assert (await book(client, cheap)).status_code == 503


@pytest.mark.parametrize(
    "said, code",
    [
        ("Delhi", "DEL"),
        ("Goa", "GOI"),
        ("GOA", "GOI"),
        ("Mumbai", "BOM"),
        ("BOM", "BOM"),
    ],
)
async def test_city_names_become_the_right_codes(duffel, settings, said, code):
    assert await flights.airport(settings, said) == code


async def test_an_unknown_place_is_explained(duffel, settings):
    with pytest.raises(flights.FlightError, match="No airport was found for Nowhere"):
        await flights.airport(settings, "Nowhere")


async def test_without_a_rate_the_airlines_price_is_shown(
    client, llm, duffel, monkeypatch
):
    async def down(*args):
        raise flights.LiveError("Exchange rates is not available right now.")

    monkeypatch.setattr(flights, "fetch", down)
    _, [cheap, _] = await searched(client, llm)
    assert cheap["rupees"] is None and cheap["currency"] == "GBP"
