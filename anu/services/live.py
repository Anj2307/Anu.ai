"""Live information: stocks, weather, currency, shop prices, hotels and flights.

Stocks use Yahoo Finance's public but unofficial endpoint and weather uses Open-Meteo's
free service. Both are fine for personal use; get a licensed source before selling this.
Prices, hotels and flights need a SerpApi key.
"""

import hashlib
import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from anu.commerce.orders import today

log = logging.getLogger(__name__)
WEATHER = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog",
    48: "freezing fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow",
    75: "heavy snow", 80: "light showers", 81: "showers", 82: "violent showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "severe thunderstorm",
}  # fmt: skip


class LiveError(Exception):
    pass


async def fetch(services, url: str, params: dict, seconds: int, name: str) -> dict:
    """GET JSON, cached. The key never contains a secret in readable form."""

    async def load():
        headers = {"User-Agent": "Mozilla/5.0 (compatible; Anu)"}
        transport = httpx.AsyncHTTPTransport(retries=2)  # only failed connections
        async with httpx.AsyncClient(
            timeout=25, headers=headers, transport=transport
        ) as http:
            reply = await http.get(url, params=params)
            reply.raise_for_status()
            return reply.json()

    text = json.dumps([url, params], sort_keys=True)
    key = "live:" + hashlib.sha256(text.encode()).hexdigest()
    try:
        return await services.cache.get_or_set(key, seconds, load)
    except (httpx.HTTPError, ValueError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", "")
        # The exception text may hold the full URL, and so the API key.
        log.warning("%s failed: %s %s", name, type(exc).__name__, status)
        raise LiveError(f"{name} is not available right now.")


# ---- stocks ----


class StockArgs(BaseModel):
    company: str = Field(
        min_length=1,
        max_length=80,
        description="Company, index or ticker, e.g. 'Infosys', 'NIFTY 50', 'AAPL'",
    )


async def stock_price(ctx, a: StockArgs):
    found = await fetch(
        ctx.services,
        "https://query1.finance.yahoo.com/v1/finance/search",
        {"q": a.company, "quotesCount": 6, "newsCount": 0},
        86400,
        "Stock search",
    )
    quotes = [q for q in found.get("quotes", []) if q.get("symbol")]
    if not quotes:
        raise LiveError("No such stock was found.")
    # An exact ticker wins, then Indian listings, then the best match.
    exact = [q for q in quotes if q["symbol"].upper() == a.company.strip().upper()]
    indian = [q for q in quotes if q["symbol"].endswith((".NS", ".BO"))]
    symbol = (exact or indian or quotes)[0]["symbol"]
    data = await fetch(
        ctx.services,
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        {"range": "1d", "interval": "1d"},
        30,
        "Stock prices",
    )
    meta = ((data.get("chart") or {}).get("result") or [{}])[0].get("meta") or {}
    price = meta.get("regularMarketPrice")
    if price is None:
        raise LiveError("There is no price for this stock right now.")
    before = meta.get("chartPreviousClose")
    zone = timezone(timedelta(seconds=meta.get("gmtoffset", 0)))
    return {
        "name": meta.get("longName") or meta.get("shortName") or symbol,
        "symbol": symbol,
        "exchange": meta.get("fullExchangeName"),
        "price": price,
        "currency": meta.get("currency"),
        "change": round(price - before, 2) if before else None,
        "change_percent": round((price / before - 1) * 100, 2) if before else None,
        "year_low": meta.get("fiftyTwoWeekLow"),
        "year_high": meta.get("fiftyTwoWeekHigh"),
        "as_of": datetime.fromtimestamp(meta.get("regularMarketTime", 0), zone),
        "note": "May be delayed. Information only, not investment advice.",
        "other_matches": [q["symbol"] for q in quotes if q["symbol"] != symbol],
    }


# ---- weather and currency ----


class PlaceArgs(BaseModel):
    place: str = Field(min_length=2, max_length=80, description="City or town")


async def weather(ctx, a: PlaceArgs):
    found = await fetch(
        ctx.services,
        "https://geocoding-api.open-meteo.com/v1/search",
        {"name": a.place, "count": 1},
        86400,
        "Weather",
    )
    if not found.get("results"):
        raise LiveError("That place was not found.")
    spot = found["results"][0]
    data = await fetch(
        ctx.services,
        "https://api.open-meteo.com/v1/forecast",
        {
            "latitude": spot["latitude"],
            "longitude": spot["longitude"],
            "current": "temperature_2m,apparent_temperature,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max",
            "timezone": "auto",
            "forecast_days": 7,
        },
        600,
        "Weather",
    )
    now, days = data["current"], data["daily"]
    return {
        "place": ", ".join(
            spot[k] for k in ("name", "admin1", "country") if spot.get(k)
        ),
        "now": {
            "celsius": now["temperature_2m"],
            "feels_like": now["apparent_temperature"],
            "sky": WEATHER.get(now["weather_code"], "unknown"),
            "local_time": now["time"],
        },
        "days": [
            {
                "date": day,
                "sky": WEATHER.get(days["weather_code"][i], "unknown"),
                "high": days["temperature_2m_max"][i],
                "low": days["temperature_2m_min"][i],
                "rain_percent": days["precipitation_probability_max"][i],
            }
            for i, day in enumerate(days["time"])
        ],
    }


class CurrencyArgs(BaseModel):
    amount: float = Field(1, gt=0, le=1e12)
    source: str = Field(pattern="^[A-Za-z]{3}$", description="Code such as USD")
    target: str = Field("INR", pattern="^[A-Za-z]{3}$")


async def convert_currency(ctx, a: CurrencyArgs):
    source, target = a.source.upper(), a.target.upper()
    if source == target:
        return {"result": a.amount, "currency": target}
    data = await fetch(
        ctx.services,
        "https://api.frankfurter.dev/v1/latest",
        {"base": source, "symbols": target},
        3600,
        "Exchange rates",
    )
    rate = data["rates"][target]
    return {
        "result": round(a.amount * rate, 2),
        "currency": target,
        "rate": rate,
        "date": data["date"],
        "note": "Daily reference rate. Banks and cards add their own margin.",
    }


# ---- prices, hotels and flights through SerpApi ----


async def serp(ctx, engine: str, seconds: int, **params) -> dict:
    data = await fetch(
        ctx.services,
        "https://serpapi.com/search.json",
        {
            "engine": engine,
            "gl": "in",
            "hl": "en",
            **params,
            "api_key": ctx.services.settings.serpapi_api_key,
        },
        seconds,
        "Search",
    )
    if data.get("error"):
        log.warning("Search: %s", str(data["error"])[:200])
        raise LiveError("The search found nothing for this.")
    return data


def check_dates(first: str, last: str = "") -> None:
    try:
        start = date.fromisoformat(first)
        end = date.fromisoformat(last) if last else start + timedelta(days=1)
    except ValueError:
        raise LiveError("Write dates as YYYY-MM-DD.")
    if start < today() or end <= start:
        raise LiveError("The dates must be in the future and in the right order.")


class TripArgs(BaseModel):
    mode: Literal["flight", "train", "bus"]
    origin: str = Field(min_length=2, max_length=60, description="City, in English")
    destination: str = Field(
        min_length=2, max_length=60, description="City, in English"
    )
    date: str = Field(description="Travel date, YYYY-MM-DD")
    passengers: int = Field(1, ge=1, le=9)


def slug(place: str) -> str:
    return quote("-".join(place.lower().split()), safe="-")


async def booking_link(ctx, a: TripArgs):
    """Where to book a trip. Anu never signs in or pays for the user."""
    check_dates(a.date)
    if a.mode == "flight":
        query = f"Flights from {a.origin} to {a.destination} on {a.date} one way"
        site, filled = "Google Flights", "route and date"
        url = f"https://www.google.com/travel/flights?q={quote(query)}"
    elif a.mode == "bus":
        site, filled = "redBus", "route"
        route = f"{slug(a.origin)}-to-{slug(a.destination)}"
        url = f"https://www.redbus.in/bus-tickets/{route}"
    else:
        site, filled = "IRCTC", "nothing"
        url = "https://www.irctc.co.in/nget/train-search"
    return {
        "site": site,
        "link": url,
        "already_filled_in": filled,
        "trip": a.model_dump(),
        "note": "Nothing is booked yet. The user signs in, picks a seat and pays.",
    }


class ProductArgs(BaseModel):
    product: str = Field(min_length=2, max_length=150)
    max_price: int = Field(0, ge=0, description="In rupees. 0 means no limit")


async def product_prices(ctx, a: ProductArgs):
    data = await serp(ctx, "google_shopping", 600, q=a.product)
    offers = [
        {
            "title": r.get("title"),
            "price": r.get("price"),
            "rupees": r.get("extracted_price"),
            "shop": r.get("source"),
            "rating": r.get("rating"),
            "link": r.get("product_link") or r.get("link"),
        }
        for r in data.get("shopping_results", [])
        if r.get("extracted_price")
    ]
    if a.max_price:
        offers = [o for o in offers if o["rupees"] <= a.max_price]
    return offers[:10] or "No offers were found."


class HotelArgs(BaseModel):
    place: str = Field(min_length=2, max_length=100)
    check_in: str = Field(description="YYYY-MM-DD")
    check_out: str = Field(description="YYYY-MM-DD")
    adults: int = Field(2, ge=1, le=10)


async def hotel_prices(ctx, a: HotelArgs):
    check_dates(a.check_in, a.check_out)
    data = await serp(
        ctx,
        "google_hotels",
        900,
        q=f"hotels in {a.place}",
        check_in_date=a.check_in,
        check_out_date=a.check_out,
        adults=a.adults,
        currency="INR",
    )
    hotels = [
        {
            "name": p.get("name"),
            "per_night": (p.get("rate_per_night") or {}).get("lowest"),
            "rupees": (p.get("rate_per_night") or {}).get("extracted_lowest"),
            "rating": p.get("overall_rating"),
            "link": p.get("link"),
        }
        for p in data.get("properties", [])
    ]
    hotels = [h for h in hotels if h["rupees"]]
    return hotels[:10] or "No hotels with prices were found."


class FlightArgs(BaseModel):
    origin: str = Field(pattern="^[A-Za-z]{3}$", description="Airport code, e.g. BLR")
    destination: str = Field(pattern="^[A-Za-z]{3}$", description="e.g. DEL")
    day: str = Field(description="YYYY-MM-DD")
    adults: int = Field(1, ge=1, le=9)


async def flight_prices(ctx, a: FlightArgs):
    check_dates(a.day)
    data = await serp(
        ctx,
        "google_flights",
        900,
        departure_id=a.origin.upper(),
        arrival_id=a.destination.upper(),
        outbound_date=a.day,
        type=2,
        adults=a.adults,
        currency="INR",
    )
    trips = []
    for trip in data.get("best_flights", []) + data.get("other_flights", []):
        legs = trip.get("flights") or []
        if not legs or not trip.get("price"):
            continue
        trips.append(
            {
                "rupees": trip["price"],
                "airline": " + ".join(
                    dict.fromkeys(x.get("airline", "") for x in legs)
                ),
                "flight": ", ".join(x.get("flight_number", "") for x in legs),
                "departs": (legs[0].get("departure_airport") or {}).get("time"),
                "arrives": (legs[-1].get("arrival_airport") or {}).get("time"),
                "minutes": trip.get("total_duration"),
                "stops": len(legs) - 1,
            }
        )
    trips.sort(key=lambda t: t["rupees"])
    return trips[:10] or "No flights with prices were found."
