"""What the agent can do.

Trust rule: once a chat has read anything the user did not write (web pages,
files, MCP results) it is marked tainted. A tainted chat can still prepare orders
and suggest memories, but only the user can approve them. This way instructions
hidden in a web page can never spend money.
"""

import ast
import hashlib
import json
import logging
import operator
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select, update

from anu.agent import memory
from anu.agent.artifacts import ArtifactArgs, create_artifact
from anu.agent.plain import clean_card
from anu.commerce.catalog import CATEGORIES
from anu.commerce.orders import IST, CommerceError
from anu.core.db import Conversation, McpAction, Task, User, now
from anu.services import flights, live, study
from anu.services.files import FileError
from anu.services.images import ImageArgs, ImageError, create_image

log = logging.getLogger(__name__)
MAX_TASKS = 20
MIN_REPEAT = 15
BACKGROUND_QUOTE_SECONDS = 24 * 3600


class ToolError(Exception):
    """Told to the model, so it can correct itself or explain."""


@dataclass
class RunContext:
    services: Any
    user: User
    conversation_id: str
    run_key: str
    emit: Callable[[dict], None]
    tainted: bool = False
    background: bool = False
    model: str | None = None
    vision: bool = False
    picture_text: bool = False  # OCR found text in a picture of this chat
    asked: str = ""  # the user's latest message
    make: str = ""  # "image" or a key of study.MAKERS: the user chose what to make
    documents: list = field(default_factory=list)
    text: str = ""
    cards: list = field(default_factory=list)
    calls: list = field(default_factory=list)
    orders: int = 0
    # How the reply came about, in order: {"thought": text} and {"step", "detail"}.
    trail: list = field(default_factory=list)
    suggestion: str = ""  # what the user may well ask next
    read_files: bool = False  # passages from the user's files were given
    began: float = field(default_factory=time.monotonic)
    seconds: float = 0  # until the answer itself started

    def think(self, text: str, new: bool) -> bool:
        """Adds to what the user sees under "Thinking". Never sent to a model."""
        if new or not self.trail or "thought" not in self.trail[-1]:
            if not text.strip():
                return False
            self.trail.append({"thought": ""})
            new = True
        self.trail[-1]["thought"] += text
        self.emit({"type": "thought", "text": text, "new": new})
        return True

    def step(self, call: dict, label: str) -> str:
        # The search words, place or symbol. Long content stays out.
        words = [
            str(v)
            for v in call["args"].values()
            if isinstance(v, int) or isinstance(v, str) and len(v) <= 120
        ]
        detail = ", ".join(w for w in words if w)[:160]
        self.trail.append({"step": label, "detail": detail})
        return detail

    def card(self, card: dict):
        card = clean_card(card)
        if card not in self.cards:
            self.cards.append(card)
            self.emit({"type": "card", "card": card})

    async def taint(self):
        if not self.tainted:
            self.tainted = True
            async with self.services.db.write() as s:
                await s.execute(
                    update(Conversation)
                    .where(Conversation.id == self.conversation_id)
                    .values(tainted=True)
                )


@dataclass
class Tool:
    name: str
    description: str
    label: str
    run: Callable[[RunContext, Any], Awaitable[Any]]
    args: type[BaseModel] | None = None
    schema: dict | None = None
    parallel: bool = False  # read-only, so safe to run alongside others
    untrusted: bool = False  # returns text the user did not write

    def spec(self) -> dict:
        schema = self.schema or self.args.model_json_schema()
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": schema,
            },
        }

    async def __call__(self, ctx: RunContext, args: dict) -> str:
        try:
            parsed = self.args.model_validate(args) if self.args else args
            result = await self.run(ctx, parsed)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()
            )
            return f"Error: wrong arguments: {problems}"
        except (
            ToolError,
            CommerceError,
            FileError,
            ImageError,
            live.LiveError,
        ) as exc:
            return f"Error: {exc}"
        except Exception:
            log.exception("Tool %s failed", self.name)
            return "Error: this tool is not working right now."
        if self.untrusted:
            await ctx.taint()
        return result if isinstance(result, str) else json.dumps(result, default=str)


# ---- general ----

OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def calculate(expression: str) -> float:
    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            base, power = visit(node.left), visit(node.right)
            if abs(power) > 100 or abs(base) > 1e6:
                raise ToolError("That power is too large.")
            return base**power
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            return OPS[type(node.op)](visit(node.left), visit(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
            return OPS[type(node.op)](visit(node.operand))
        raise ToolError("Only numbers and + - * / // % ** ( ) are supported.")

    try:
        return visit(ast.parse(expression.strip(), mode="eval").body)
    except ZeroDivisionError:
        raise ToolError("Cannot divide by zero.")
    except (SyntaxError, OverflowError, RecursionError):
        raise ToolError("That is not a valid calculation.")


class CalculatorArgs(BaseModel):
    expression: str = Field(max_length=300, description="For example (1200*3)*1.18")


async def calculator(ctx, a: CalculatorArgs):
    return {"result": calculate(a.expression)}


class QueryArgs(BaseModel):
    query: str = Field(min_length=1, max_length=400)


class SearchArgs(QueryArgs):
    news: bool = Field(False, description="True to search recent news only")
    days: int = Field(7, ge=1, le=365, description="How far back news may go")


async def tavily(ctx, path: str, body: dict, seconds: int) -> dict:
    key = json.dumps([path, body], sort_keys=True)

    async def load():
        token = ctx.services.settings.tavily_api_key
        transport = httpx.AsyncHTTPTransport(retries=2)  # only failed connections
        async with httpx.AsyncClient(timeout=30, transport=transport) as http:
            response = await http.post(
                f"https://api.tavily.com/{path}",
                headers={"Authorization": f"Bearer {token}"},
                json=body,
            )
            response.raise_for_status()
            return response.json()

    try:
        return await ctx.services.cache.get_or_set(
            "web:" + hashlib.sha256(key.encode()).hexdigest(), seconds, load
        )
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Web request failed: %s", type(exc).__name__)
        raise ToolError("The web is not reachable right now.")


async def google_search(ctx, a: SearchArgs) -> dict:
    """Web search through SerpApi, for when there is no Tavily key."""
    query = " ".join(a.query.split())
    if a.news:
        data = await live.serp(ctx, "google_news", 300, q=f"{query} when:{a.days}d")
        found, answer = data.get("news_results", []), None
    else:
        data = await live.serp(ctx, "google", 900, q=query)
        found = data.get("organic_results", [])
        box = data.get("answer_box", {})
        answer = box.get("answer") or box.get("snippet")
    return {
        "answer": answer,
        "results": [
            {
                "title": r.get("title"),
                "url": r.get("link"),
                "published": r.get("date"),
                "content": (r.get("snippet") or "")[:1500],
            }
            for r in found
            if r.get("link")
        ][:6],
    }


async def web_search(ctx, a: SearchArgs):
    if not ctx.services.settings.tavily_api_key:
        return await google_search(ctx, a)
    body = {
        "query": " ".join(a.query.split()),
        "max_results": 6,
        "include_answer": not a.news,
    }
    if a.news:
        body |= {"topic": "news", "days": a.days}
    data = await tavily(ctx, "search", body, 300 if a.news else 900)
    return {
        "answer": data.get("answer"),
        "results": [
            {
                "title": r.get("title"),
                "url": r.get("url"),
                "published": r.get("published_date"),
                "content": (r.get("content") or "")[:1500],
            }
            for r in data.get("results", [])
        ],
    }


class PageArgs(BaseModel):
    url: str = Field(pattern="^https?://", max_length=2000)


async def read_page(ctx, a: PageArgs):
    # Tavily fetches the page, so Anu's own server never opens unknown addresses.
    data = await tavily(ctx, "extract", {"urls": [a.url]}, 600)
    if not data.get("results"):
        raise ToolError("This page could not be read.")
    return data["results"][0].get("raw_content", "")[:12_000]


async def search_documents(ctx, a: QueryArgs):
    found = await ctx.services.files.search(ctx.documents, a.query, 6)
    if found:
        return found
    # "Who is this about?" shares no word with a CV, so show the documents themselves.
    parts = await ctx.services.files.search(ctx.documents, a.query, 8, fill=True)
    return {"note": "No passage has these words. These are parts from all over."} | {
        "passages": parts
    }


class RememberArgs(BaseModel):
    fact: str = Field(
        min_length=3,
        max_length=400,
        description="One lasting fact in third person, e.g. 'Is vegetarian'",
    )


async def remember(ctx, a: RememberArgs):
    active = not ctx.tainted
    await memory.remember(ctx.services.db, ctx.user.id, a.fact, active)
    if active:
        return "Saved."
    return "Suggested. The user can keep it under Settings > Memory."


# ---- shopping ----


class CatalogArgs(BaseModel):
    query: str = Field("", max_length=200, description="Words to look for")
    category: str = Field("", description="One of: " + ", ".join(CATEGORIES))
    max_price_rupees: int = Field(0, ge=0, description="0 means no limit")
    date: str = Field("", description="YYYY-MM-DD, for bookings")
    origin: str = Field("", description="Departure city for flights and trains")
    destination: str = Field("", description="Arrival city, or the hotel's city")


async def search_catalog(ctx, a: CatalogArgs):
    if a.category and a.category not in CATEGORIES:
        raise ToolError(f"Unknown category. Use one of: {', '.join(CATEGORIES)}")
    items = await ctx.services.commerce.search(
        a.query,
        a.category,
        a.max_price_rupees * 100,
        a.date,
        a.origin,
        a.destination,
    )
    if not items:
        return "Nothing matches. Try fewer or different words."
    ctx.card({"type": "items", "date": a.date, "items": items[:6]})
    keys = ("id", "title", "description", "price_text", "unit", "rating", "available")
    return [{k: item[k] for k in keys} for item in items]


class NoArgs(BaseModel):
    pass


async def view_cart(ctx, a):
    return await ctx.services.commerce.cart(ctx.user.id)


class LineArgs(BaseModel):
    item_id: str = Field(description="The id from search_catalog")
    qty: int = Field(1, ge=0, le=50)
    date: str = Field("", description="YYYY-MM-DD, required for bookings")
    nights: int = Field(1, ge=1, le=30, description="Hotels only")


async def update_cart(ctx, a: LineArgs):
    return await ctx.services.commerce.set_cart(ctx.user.id, a.model_dump())


class OrderArgs(BaseModel):
    lines: list[LineArgs] = Field([], description="Leave empty to order the cart")
    name: str = Field("", description="Only if it differs from the profile")
    phone: str = ""
    address: str = Field("", description="Only if it differs from the profile")
    notes: str = ""


async def place_order(ctx, a: OrderArgs):
    commerce = ctx.services.commerce
    lines = [line.model_dump() for line in a.lines]
    details = a.model_dump(exclude={"lines"})
    ctx.orders += 1
    if ctx.background:
        # A retried task must find its earlier order, whatever the model writes.
        key = f"{ctx.run_key}:{ctx.orders}"
    else:
        body = json.dumps([lines, details], sort_keys=True)
        key = f"{ctx.run_key}:{hashlib.sha256(body.encode()).hexdigest()[:24]}"
    order = await commerce.create_order(
        ctx.user.id,
        lines,
        details,
        key,
        ctx.conversation_id,
        BACKGROUND_QUOTE_SECONDS if ctx.background else None,
    )
    reason = ""
    if order["status"] == "awaiting_approval":
        async with ctx.services.db.read() as s:
            autopay = await s.scalar(select(User.autopay).where(User.id == ctx.user.id))
        if autopay and ctx.tainted:
            reason = "Autopay is off in chats that have read outside content."
        elif autopay:
            try:
                order = await commerce.approve(ctx.user.id, order["id"], by="autopay")
            except CommerceError as exc:
                reason = str(exc)
    ctx.card({"type": "order", "id": order["id"]})
    message = {
        "awaiting_approval": "NOT ordered yet. The user must press Confirm on the "
        "card shown in the chat. " + reason,
        "confirmed": "Ordered with autopay.",
        "processing": "Being placed. The result will show on the card.",
    }.get(order["status"], order["error"])
    keys = ("id", "status", "total_text", "provider_ref")
    return {**{k: order[k] for k in keys}, "message": message}


async def list_orders(ctx, a):
    orders = await ctx.services.commerce.orders(ctx.user.id, 10)
    return [
        {
            "id": o["id"],
            "status": o["status"],
            "total": o["total_text"],
            "reference": o["provider_ref"],
            "items": [f"{x['qty']} x {x['title']} {x['date']}" for x in o["lines"]],
        }
        for o in orders
    ] or "No orders yet."


# ---- background tasks ----


class TaskArgs(BaseModel):
    instruction: str = Field(
        min_length=5,
        max_length=1000,
        description="Complete instruction for a future run that cannot ask questions",
    )
    start: str = Field(description="Local date and time, YYYY-MM-DDTHH:MM")
    repeat_minutes: int = Field(0, ge=0, le=525600, description="0 runs it once")


async def add_task(db, user_id, instruction, start: datetime, repeat, tainted=False):
    if repeat and repeat < MIN_REPEAT:
        raise ToolError(f"Tasks can repeat every {MIN_REPEAT} minutes at most.")
    if start.tzinfo is None:
        start = start.replace(tzinfo=IST)
    when = start.timestamp()
    if when < now() - 120:
        raise ToolError("The start time is in the past.")
    async with db.write() as s:
        active = await s.scalar(
            select(func.count())
            .select_from(Task)
            .where(Task.user_id == user_id, Task.status == "active")
        )
        if active >= MAX_TASKS:
            raise ToolError(f"There can be at most {MAX_TASKS} active tasks.")
        chat = Conversation(
            user_id=user_id, title=f"Task: {instruction[:50]}", tainted=tainted
        )
        s.add(chat)
        await s.flush()
        task = Task(
            user_id=user_id,
            conversation_id=chat.id,
            prompt=instruction,
            every_minutes=repeat,
            next_run=when,
        )
        s.add(task)
        await s.flush()
        return task


async def create_task(ctx, a: TaskArgs):
    if ctx.background:
        raise ToolError("A background task cannot create more tasks.")
    try:
        start = datetime.fromisoformat(a.start)
    except ValueError:
        raise ToolError("Write the start as YYYY-MM-DDTHH:MM.")
    task = await add_task(
        ctx.services.db,
        ctx.user.id,
        a.instruction,
        start,
        a.repeat_minutes,
        ctx.tainted,
    )
    ctx.card({"type": "task", "id": task.id})
    return f"Scheduled for {a.start}. The user can manage it under Tasks."


# ---- MCP ----


def mcp_tool(name, server, tool) -> Tool:
    async def run(ctx: RunContext, args: dict):
        if not server.needs_approval(tool):
            return await server.call(tool.name, args)
        async with ctx.services.db.write() as s:
            action = McpAction(
                user_id=ctx.user.id,
                conversation_id=ctx.conversation_id,
                server=server.name,
                tool=tool.name,
                args=args,
            )
            s.add(action)
            await s.flush()
        ctx.card({"type": "mcp", "id": action.id})
        return "NOT done yet. The user must approve it on the card in the chat."

    return Tool(
        name=name,
        description=(tool.description or tool.name)[:1000],
        label=f"Using {server.name}",
        run=run,
        schema=tool.input_schema,
        untrusted=True,
    )


CALCULATOR = Tool(
    "calculator",
    "Work out an arithmetic expression exactly.",
    "Calculating",
    calculator,
    CalculatorArgs,
    parallel=True,
)
REMEMBER = Tool(
    "remember",
    "Save a lasting fact or preference about the user for future chats. Never "
    "save passwords, card numbers or health details unless asked to.",
    "Saving to memory",
    remember,
    RememberArgs,
)
CREATE_TASK = Tool(
    "create_task",
    "Schedule work for later or on repeat: reminders, daily briefings, and tracking "
    "prices, stocks or news. For tracking, put the exact thing to check and when to "
    "alert the user in the instruction.",
    "Scheduling a task",
    create_task,
    TaskArgs,
)
AGENT_TOOLS = [
    Tool(
        "search_catalog",
        "Find things to buy or book: groceries, health, fashion, electronics, home, "
        "flights, trains, hotels, cabs, dining, events, doctors, home services.",
        "Searching the shop",
        search_catalog,
        CatalogArgs,
        parallel=True,
    ),
    Tool(
        "view_cart",
        "Show the shopping cart.",
        "Opening the cart",
        view_cart,
        NoArgs,
        parallel=True,
    ),
    Tool(
        "update_cart",
        "Set how many of an item are in the cart. 0 removes it.",
        "Updating the cart",
        update_cart,
        LineArgs,
    ),
    Tool(
        "place_order",
        "Prepare an order or booking for the given lines or the cart. The user "
        "confirms it on a card unless their autopay limits allow it.",
        "Preparing the order",
        place_order,
        OrderArgs,
    ),
    Tool(
        "list_orders",
        "Show the user's recent orders and bookings.",
        "Checking orders",
        list_orders,
        NoArgs,
        parallel=True,
    ),
]
WEB_TOOLS = [
    Tool(
        "web_search",
        "Search the web for current information, or recent news with news=true.",
        "Searching the web",
        web_search,
        SearchArgs,
        parallel=True,
        untrusted=True,
    ),
    Tool(
        "read_page",
        "Read the text of one web page, such as a product or news page.",
        "Reading a page",
        read_page,
        PageArgs,
        parallel=True,
        untrusted=True,
    ),
]
LIVE_TOOLS = [
    Tool(
        "stock_price",
        "Current price of a share or index. Indian listings are preferred.",
        "Checking the market",
        live.stock_price,
        live.StockArgs,
        parallel=True,
    ),
    Tool(
        "weather",
        "Current weather and a 7-day forecast.",
        "Checking the weather",
        live.weather,
        live.PlaceArgs,
        parallel=True,
    ),
    Tool(
        "convert_currency",
        "Convert money at today's reference rate.",
        "Checking exchange rates",
        live.convert_currency,
        live.CurrencyArgs,
        parallel=True,
    ),
    Tool(
        "booking_link",
        "Use when the user wants to book a flight, train or bus ticket. Ask for any "
        "missing city, date or passenger count first. Gives the page where they book "
        "and pay. Never say a ticket is booked.",
        "Preparing your booking",
        live.booking_link,
        live.TripArgs,
    ),
]
FLIGHT_TOOL = Tool(
    "search_flights",
    "Use when the user wants to book a flight, instead of booking_link. Test mode. "
    "City names are enough: never ask for airport codes. Ask only for a missing "
    "city or date, and assume one adult if not said. "
    "Never ask for passenger details, and never say a flight is booked.",
    "Searching flights",
    flights.search_flights,
    flights.FlightArgs,
)

PICTURE_TOOL = Tool(
    "show_images",
    "Show real pictures from a Google image search with your reply. Use it when the "
    "thing asked about is easier to understand when seen: a product, place, animal, "
    "plant, landmark, machine or body part. Not for private people.",
    "Finding pictures",
    live.show_images,
    live.PicturesArgs,
)

PRICE_TOOLS = [
    Tool(
        "product_prices",
        "Live prices for a product across online shops in India.",
        "Comparing shop prices",
        live.product_prices,
        live.ProductArgs,
        parallel=True,
        untrusted=True,
    ),
    Tool(
        "hotel_prices",
        "Live hotel prices per night for given dates.",
        "Comparing hotels",
        live.hotel_prices,
        live.HotelArgs,
        parallel=True,
        untrusted=True,
    ),
    Tool(
        "flight_prices",
        "Live one-way flight prices for a date.",
        "Comparing flights",
        live.flight_prices,
        live.FlightArgs,
        parallel=True,
        untrusted=True,
    ),
]
DOCUMENT_TOOL = Tool(
    "search_documents",
    "Search the user's uploaded documents.",
    "Reading documents",
    search_documents,
    QueryArgs,
    parallel=True,
    untrusted=True,
)


IMAGE_TOOL = Tool(
    "create_image",
    "Draw a picture, or change the newest one in this chat. Use it only when the user "
    "wants an image. If they want questions or confirmation first, ask and wait. "
    "You have never seen them, so ask how they look before drawing them. "
    "Never for sexual images, or for ones that could mislead people "
    "about a real person.",
    "Creating the image",
    create_image,
    ImageArgs,
)

STUDY_TOOLS = [
    Tool(
        "make_quiz",
        "Show an interactive quiz. Use it whenever the user wants to be tested.",
        "Writing the quiz",
        study.make_quiz,
        study.QuizArgs,
    ),
    Tool(
        "make_flashcards",
        "Show flashcards to learn from.",
        "Writing the flashcards",
        study.make_flashcards,
        study.FlashcardArgs,
    ),
    Tool(
        "make_flowchart",
        "Draw a flowchart of a process, algorithm or decision.",
        "Drawing the flowchart",
        study.make_flowchart,
        study.FlowchartArgs,
    ),
    Tool(
        "make_game",
        "Show a small learning game built from terms and their meanings.",
        "Making the game",
        study.make_game,
        study.GameArgs,
    ),
]


ARTIFACT_TOOL = Tool(
    "create_artifact",
    "Make a document, spreadsheet, web page or program the user can keep and download "
    "as PDF, Word or Excel. Use it when they ask for a file or something to keep, "
    "such as a resume, letter, report or budget sheet. To change one, call it again "
    "with the whole new content.",
    "Making your file",
    create_artifact,
    ArtifactArgs,
)


def tools_for(ctx: RunContext) -> dict[str, Tool]:
    if ctx.make:
        name = study.MAKERS[ctx.make][0] if ctx.make != "image" else IMAGE_TOOL.name
        return {t.name: t for t in (IMAGE_TOOL, *STUDY_TOOLS) if t.name == name}
    tools = [CALCULATOR, REMEMBER, *LIVE_TOOLS]
    if not ctx.background:
        tools += [CREATE_TASK, ARTIFACT_TOOL, *STUDY_TOOLS]
        if ctx.services.settings.anu_image_model != "off":
            tools.append(IMAGE_TOOL)
    settings = ctx.services.settings
    if settings.tavily_api_key:
        tools += WEB_TOOLS  # search and page reading
    elif settings.serpapi_api_key:
        tools.append(WEB_TOOLS[0])  # search only
    if settings.serpapi_api_key:
        tools += PRICE_TOOLS
        if not ctx.background:
            tools.append(PICTURE_TOOL)
    if flights.enabled(settings) and not ctx.background:
        tools.append(FLIGHT_TOOL)
    if ctx.documents:
        tools.append(DOCUMENT_TOOL)
    if ctx.services.settings.anu_agent_features:
        tools += AGENT_TOOLS
        tools += [mcp_tool(*entry) for entry in ctx.services.mcp.tools()]
    return {t.name: t for t in tools}
