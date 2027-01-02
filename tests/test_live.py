import json
from datetime import datetime, timedelta

import httpx
import pytest

from anu.agent.llm import LLMError
from anu.commerce.orders import IST, today
from anu.core.db import Task, now
from anu.services import live
from anu.services.worker import Worker
from tests.conftest import messages, new_chat, say

SOON = (today() + timedelta(days=20)).isoformat()
LATER = (today() + timedelta(days=22)).isoformat()


@pytest.fixture
def web(monkeypatch, settings):
    """Answers outgoing requests from a table of URL parts, recording each one."""
    settings.tavily_api_key = settings.serpapi_api_key = "secret-key"
    answers, sent = {}, []

    def handle(request):
        sent.append(request)
        for part, answer in answers.items():
            if part in str(request.url):
                if isinstance(answer, int):
                    return httpx.Response(answer)
                return httpx.Response(200, json=answer)
        return httpx.Response(404)

    real = httpx.AsyncClient

    def client(**kw):
        return real(**{**kw, "transport": httpx.MockTransport(handle)})

    monkeypatch.setattr(live.httpx, "AsyncClient", client)
    return answers, sent


async def use(client, llm, name, args):
    """Have the model call one tool; return what the tool told it."""
    llm.script = [[(name, args)], "done"]
    await say(client, await new_chat(client))
    return llm.seen[-1][-1].content


async def test_stock_prefers_the_indian_listing(client, llm, web):
    web[0]["finance/search"] = {"quotes": [{"symbol": "INFY"}, {"symbol": "INFY.NS"}]}
    meta = {"regularMarketPrice": 110, "chartPreviousClose": 100, "currency": "INR"}
    web[0]["chart/INFY.NS"] = {"chart": {"result": [{"meta": meta}]}}
    told = json.loads(await use(client, llm, "stock_price", {"company": "Infosys"}))
    assert told["symbol"] == "INFY.NS" and told["change_percent"] == 10.0


async def test_prices_are_cached_and_sorted(client, llm, web):
    trip = {"flights": [{"airline": "A", "flight_number": "A1"}], "price": 5000}
    cheap = {"flights": [{"airline": "B"}, {"airline": "B"}], "price": 4000}
    web[0]["serpapi"] = {"best_flights": [trip], "other_flights": [cheap]}
    args = {"origin": "blr", "destination": "DEL", "day": SOON}
    told = json.loads(await use(client, llm, "flight_prices", args))
    assert [(t["rupees"], t["stops"]) for t in told] == [(4000, 1), (5000, 0)]
    await use(client, llm, "flight_prices", args)
    assert len(web[1]) == 1


async def test_hotels_and_products(client, llm, web):
    rate = {"lowest": "₹1,900", "extracted_lowest": 1900}
    web[0]["google_hotels"] = {"properties": [{"name": "Inn", "rate_per_night": rate}]}
    args = {"place": "Goa", "check_in": SOON, "check_out": LATER}
    assert "Inn" in await use(client, llm, "hotel_prices", args)
    offers = [{"title": t, "extracted_price": p} for t, p in (("A", 900), ("B", 2000))]
    web[0]["google_shopping"] = {"shopping_results": offers}
    told = await use(
        client, llm, "product_prices", {"product": "x1", "max_price": 1000}
    )
    assert [o["title"] for o in json.loads(told)] == ["A"]
    past = {"place": "Goa", "check_in": "2020-01-01", "check_out": "2020-01-02"}
    assert "future" in await use(client, llm, "hotel_prices", past)


async def test_failures_do_not_leak_the_key(client, llm, web, caplog):
    web[0]["serpapi"] = 500
    told = await use(client, llm, "product_prices", {"product": "phone"})
    assert told == "Error: Search is not available right now."
    assert "secret-key" not in caplog.text


async def test_news_search(client, llm, web):
    web[0]["tavily.com/search"] = {"results": [{"title": "Big news", "url": "u"}]}
    told = await use(client, llm, "web_search", {"query": "india", "news": True})
    assert "Big news" in told
    assert json.loads(web[1][0].content)["topic"] == "news"


# ---- tracking ----


async def add(client, every=60):
    start = datetime.now(IST).isoformat()
    body = {"prompt": "Check the price", "start": start, "every_minutes": every}
    reply = await client.post("/api/tasks", json=body)
    assert reply.status_code == 200, reply.text
    return (await client.get("/api/tasks")).json()[0]


async def test_tracking_runs_reports_and_reschedules(app, client, llm):
    task = await add(client)
    llm.default = "No alert: 100 rupees"
    worker = Worker(app.state.services)
    await worker.tick()
    await worker.tick()  # not due again yet
    after = (await client.get("/api/tasks")).json()[0]
    assert after["last"] == "No alert: 100 rupees" and after["status"] == "active"
    assert after["next_run"] == pytest.approx(task["next_run"] + 3600)
    assert len(await messages(client, task["chat_id"])) == 2
    assert "scheduled task" in llm.seen[-1][0].content
    assert "create_task" not in llm.tools[-1]


async def test_one_worker_wins_and_single_tasks_finish(app, client):
    import asyncio

    task = await add(client, every=0)
    await asyncio.gather(*(Worker(app.state.services).tick() for _ in range(4)))
    assert len(await messages(client, task["chat_id"])) == 2
    assert (await client.get("/api/tasks")).json()[0]["status"] == "done"


async def test_failing_repeating_task_skips_ahead_then_pauses(app, client, llm):
    task = await add(client)
    llm.script = [LLMError("busy")] * 15
    for _ in range(15):
        await Worker(app.state.services).tick()
        async with app.state.services.db.write() as s:
            row = await s.get(Task, task["id"])
            row.lease_until = 0  # skip the waiting time
        if row.failures == 3:  # waits for the next hour, but keeps going
            assert row.status == "active" and row.next_run > now()
        if row.failures == 5:
            shown = (await client.get("/api/tasks")).json()[0]
            assert shown["failing"] and shown["status"] == "active"
        async with app.state.services.db.write() as s:
            (await s.get(Task, task["id"])).next_run = now() - 1
    assert row.status == "paused" and row.failures == 15


async def test_failing_single_task_pauses_and_success_clears_failures(app, client, llm):
    task = await add(client, every=0)
    repeating = await add(client)
    worker = Worker(app.state.services)
    llm.script = [LLMError("busy")] * 6
    for _ in range(4):
        await worker.tick()
        async with app.state.services.db.write() as s:
            once = await s.get(Task, task["id"])
            other = await s.get(Task, repeating["id"])
            once.lease_until = other.lease_until = 0
            other.next_run = now() - 1
    assert once.status == "paused" and once.failures == 3
    assert other.status == "active" and other.failures == 0


async def test_missed_runs_are_not_repeated(app, client):
    task = await add(client)
    async with app.state.services.db.write() as s:
        (await s.get(Task, task["id"])).next_run = now() - 10 * 3600 - 5
    await Worker(app.state.services).tick()
    after = (await client.get("/api/tasks")).json()[0]
    assert now() < after["next_run"] <= now() + 3600


async def test_tasks_from_chat_and_control(client, other, llm):
    start = (datetime.now(IST) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
    args = {"instruction": "Watch gold", "start": start, "repeat_minutes": 60}
    assert "Scheduled" in await use(client, llm, "create_task", args)
    task = (await client.get("/api/tasks")).json()[0]
    assert (await other.get("/api/tasks")).json() == []
    for call in (
        other.post(f"/api/tasks/{task['id']}/pause"),
        other.delete(f"/api/tasks/{task['id']}"),
    ):
        assert (await call).status_code == 404
    await client.post(f"/api/tasks/{task['id']}/pause")
    assert (await client.get("/api/tasks")).json()[0]["status"] == "paused"
    await client.delete(f"/api/tasks/{task['id']}")
    assert (await client.get("/api/tasks")).json() == []
    fast = {"prompt": "Too often", "start": start, "every_minutes": 5}
    assert (await client.post("/api/tasks", json=fast)).status_code == 400


async def test_search_uses_serpapi_without_a_tavily_key(client, llm, web, settings):
    settings.tavily_api_key = ""
    hit = {"title": "Found it", "link": "https://e.com", "snippet": "Body"}
    web[0]["engine=google_news_light"] = {"news_results": [{**hit, "title": "Fresh"}]}
    web[0]["engine=google_light&"] = {"organic_results": [hit]}
    told = await use(client, llm, "web_search", {"query": "india"})
    assert "Found it" in told and "https://e.com" in told
    assert "web_search" in llm.tools[-1] and "read_page" not in llm.tools[-1]
    told = await use(client, llm, "web_search", {"query": "india", "news": True})
    assert "Fresh" in told
    assert web[1][-1].url.params["tbs"] == "qdr:w"  # the last 7 days


async def test_booking_gives_a_link_and_books_nothing(client, llm):
    trip = {"origin": "New Delhi", "destination": "Jaipur", "date": SOON}
    told = await use(client, llm, "booking_link", {**trip, "mode": "bus"})
    assert "redbus.in/bus-tickets/new-delhi-to-jaipur" in told
    assert "Nothing is booked" in told
    past = {**trip, "mode": "train", "date": "2020-01-01"}
    assert "future" in await use(client, llm, "booking_link", past)


async def test_pictures_come_only_from_allowed_hosts(client, llm, web):
    good = "https://encrypted-tbn0.gstatic.com/images?q=1"
    found = [
        {"thumbnail": good, "link": "https://e.com/a", "title": "Good"},
        {"thumbnail": "https://evil.example/x.png", "link": "https://e.com/b"},
        {"thumbnail": "https://serpapi.com.evil.example/x", "link": "https://e.com/c"},
        {"thumbnail": good, "link": "javascript:alert(1)"},
    ]
    web[0]["google_images"] = {"images_results": found}
    llm.script = [[("show_images", {"query": "red panda"})], "Here it is"]
    events = await say(client, await new_chat(client))
    [card] = [e["card"] for e in events if e["type"] == "card"]
    assert [i["page"] for i in card["images"]] == ["https://e.com/a"]
    assert "gstatic" not in llm.seen[-1][-1].content
    reply = await client.get("/")
    assert "https://*.gstatic.com" in reply.headers["content-security-policy"]


def test_which_requests_get_pictures():
    shown = live.picture_subject
    assert shown("Give me an overview of the Sony WH-1000XM5 headphones.") == (
        "Sony WH-1000XM5 headphones"
    )
    assert shown("What does a red panda look like?") == "red panda"
    for text in ("Hi", "what is 2+2", "explain this code", "tell me about yourself"):
        assert shown(text) == ""


async def test_pictures_appear_even_if_the_model_asks_for_none(client, llm, web):
    good = "https://serpapi.com/searches/a.jpeg"
    web[0]["google_images"] = {
        "images_results": [{"thumbnail": good, "link": "https://e.com"}]
    }
    events = await say(client, await new_chat(client), "Tell me about the Taj Mahal")
    assert [e["card"]["type"] for e in events if e["type"] == "card"] == ["gallery"]
    assert web[1][0].url.params["q"] == "Taj Mahal"


async def test_the_same_search_is_not_done_twice(client, llm, web, settings):
    settings.tavily_api_key = ""
    hit = {"title": "Found it", "link": "https://e.com", "snippet": "Body"}
    web[0]["engine=google_light&"] = {"organic_results": [hit]}
    queries = [
        "Infosys share price 2027",
        f"Why Infosys stock price {today():%d %B %Y}",
        "TCS price",
    ]
    llm.script = [*([("web_search", {"query": q})] for q in queries), "Done"]
    await say(client, await new_chat(client), "How is Infosys doing? Search")
    assert [r.url.params["q"] for r in web[1]] == [queries[0], queries[2]]
    assert "already searched" in str(llm.seen[2])
