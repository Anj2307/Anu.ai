"""Shopping and booking.

An order moves through these states, each step a single atomic UPDATE:

    awaiting_approval -> processing -> confirmed -> cancelling -> cancelled
            |                |
         expired           failed

Nothing is bought without an approval. That is either the user pressing Confirm,
or autopay, which only works inside spending limits the user set themselves.
"""

import hashlib
import logging
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from anu.commerce.catalog import CATEGORIES
from anu.core.db import (
    Audit,
    Booking,
    CartLine,
    Item,
    Order,
    Slot,
    SpendDay,
    User,
    now,
)
from anu.services.search import Bm25

log = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))
QUOTE_SECONDS = 15 * 60
STUCK_SECONDS = 60
CATALOG_TTL = 60


class CommerceError(Exception):
    """A problem worth showing to the user as it is."""


def today() -> date:
    return datetime.now(IST).date()


def rupees(paise: int) -> str:
    whole, part = divmod(paise, 100)
    return f"₹{whole:,}" + (f".{part:02d}" if part else "")


class Provider(Protocol):
    """What a real merchant integration has to implement.

    `book` must be idempotent per order id: it is retried after a crash.
    """

    name: str

    async def book(self, order: Order) -> str: ...

    async def cancel(self, order: Order) -> None: ...


def slots_for(line: dict) -> list[str]:
    """The dates a line occupies. Products have no date, hotels one per night."""
    if not line["date"]:
        return [""]
    start = date.fromisoformat(line["date"])
    return [(start + timedelta(days=n)).isoformat() for n in range(line["nights"])]


class SandboxProvider:
    """Demo merchant backed by the local database. No real money or booking."""

    name = "sandbox"

    def __init__(self, db):
        self.db = db

    async def book(self, order: Order) -> str:
        try:
            async with self.db.write() as s:
                done = await s.get(Booking, order.id)
                if done:
                    return done.ref
                ref = "ANU-" + secrets.token_hex(4).upper()
                s.add(Booking(order_id=order.id, ref=ref))
                await s.flush()
                for line in order.lines:
                    for day in slots_for(line):
                        await self._take(s, line, day)
                return ref
        except IntegrityError:
            # Another process booked this order, or created the slot, first.
            async with self.db.read() as s:
                done = await s.get(Booking, order.id)
            if done:
                return done.ref
            raise

    async def _take(self, s, line: dict, day: str):
        item = await s.get(Item, line["item_id"])
        if item is None:
            raise CommerceError(f"{line['title']} is no longer available.")
        if await s.get(Slot, (item.id, day)) is None:
            s.add(Slot(item_id=item.id, date=day, used=0))
            await s.flush()
        taken = await s.execute(
            update(Slot)
            .where(
                Slot.item_id == item.id,
                Slot.date == day,
                Slot.used + line["qty"] <= item.capacity,
            )
            .values(used=Slot.used + line["qty"])
        )
        if taken.rowcount != 1:
            raise CommerceError(f"{line['title']} just sold out.")

    async def cancel(self, order: Order) -> None:
        async with self.db.write() as s:
            changed = await s.execute(
                update(Booking)
                .where(Booking.order_id == order.id, Booking.cancelled.is_(False))
                .values(cancelled=True)
            )
            if changed.rowcount != 1:
                return
            for line in order.lines:
                await s.execute(
                    update(Slot)
                    .where(
                        Slot.item_id == line["item_id"],
                        Slot.date.in_(slots_for(line)),
                    )
                    .values(used=Slot.used - line["qty"])
                )


def item_dict(item: Item) -> dict:
    return {
        "id": item.id,
        "category": item.category,
        "kind": item.kind,
        "title": item.title,
        "description": item.description,
        "price": item.price,
        "price_text": rupees(item.price),
        "unit": item.unit,
        "rating": item.rating,
        "capacity": item.capacity,
        "attrs": item.attrs,
    }


def order_dict(order: Order) -> dict:
    status = order.status
    if status == "awaiting_approval" and order.expires_at < now():
        status = "expired"
    return {
        "id": order.id,
        "status": status,
        "lines": order.lines,
        "total": order.total,
        "total_text": rupees(order.total),
        "details": order.details,
        "approved_by": order.approved_by,
        "provider": order.provider,
        "provider_ref": order.provider_ref,
        "error": order.error,
        "created_at": order.created_at,
        "expires_at": order.expires_at,
        "conversation_id": order.conversation_id,
    }


class Commerce:
    def __init__(self, db, cache, provider: Provider | None = None):
        self.db = db
        self.cache = cache
        self.provider = provider or SandboxProvider(db)
        self._index_key = ""
        self._index: Bm25 | None = None

    # ---- catalogue ----

    async def catalog(self) -> list[dict]:
        async def load():
            async with self.db.read() as s:
                rows = await s.scalars(select(Item).order_by(Item.category, Item.id))
                return [item_dict(i) for i in rows]

        return await self.cache.get_or_set("catalog", CATALOG_TTL, load) or []

    async def search(
        self,
        query: str = "",
        category: str = "",
        max_price: int = 0,
        day: str = "",
        origin: str = "",
        destination: str = "",
        limit: int = 8,
    ) -> list[dict]:
        items = await self.catalog()

        def matches(item):
            attrs = item["attrs"]
            return (
                (not category or item["category"] == category)
                and (not max_price or item["price"] <= max_price)
                and (not origin or attrs.get("from", "").lower() == origin.lower())
                and (
                    not destination
                    or destination.lower()
                    in (attrs.get("to", "").lower(), attrs.get("city", "").lower())
                )
            )

        allowed = {i for i, item in enumerate(items) if matches(item)}
        if query.strip():
            hits = self._search_index(items).search(query, limit, allowed)
            found = [items[i] for i, _ in hits]
            # With exact filters given, unmatched wording should not hide results.
            if not found and (category or origin or destination):
                found = [items[i] for i in sorted(allowed)][:limit]
        else:
            found = [items[i] for i in sorted(allowed)][:limit]
        return await self._with_availability(found, day)

    def _search_index(self, items) -> Bm25:
        texts = [
            f"{i['title']} {i['title']} {i['description']} {CATEGORIES[i['category']]}"
            for i in items
        ]
        key = hashlib.sha256("\n".join(texts).encode()).hexdigest()
        if key != self._index_key:
            self._index, self._index_key = Bm25(texts), key
        return self._index

    async def _with_availability(self, items: list[dict], day: str) -> list[dict]:
        async with self.db.read() as s:
            rows = await s.execute(
                select(Slot.item_id, Slot.used).where(
                    Slot.item_id.in_([i["id"] for i in items]),
                    Slot.date.in_(["", day]),
                )
            )
            used = {item_id: n for item_id, n in rows}
        return [
            {**i, "available": max(0, i["capacity"] - used.get(i["id"], 0))}
            for i in items
        ]

    # ---- cart ----

    async def cart(self, user_id: str) -> dict:
        async with self.db.read() as s:
            rows = await s.execute(
                select(CartLine, Item)
                .join(Item, Item.id == CartLine.item_id)
                .where(CartLine.user_id == user_id)
                .order_by(Item.title)
            )
            lines = [self._line(item, c) for c, item in rows]
        total = sum(line["amount"] for line in lines)
        return {"lines": lines, "total": total, "total_text": rupees(total)}

    async def set_cart(self, user_id: str, line: dict, add: bool = False) -> dict:
        """Set a line's quantity (0 removes it), or add to it."""
        qty = int(line.get("qty", 1))
        async with self.db.write() as s:
            existing = await s.get(
                CartLine, (user_id, line["item_id"], line.get("date") or "")
            )
            if add and existing:
                qty += existing.qty
            if qty <= 0:
                if existing:
                    await s.delete(existing)
            else:
                clean = await self._validated(s, {**line, "qty": qty})
                if existing:
                    existing.qty, existing.nights = qty, clean["nights"]
                else:
                    s.add(
                        CartLine(
                            user_id=user_id,
                            item_id=clean["item_id"],
                            date=clean["date"],
                            nights=clean["nights"],
                            qty=qty,
                        )
                    )
        return await self.cart(user_id)

    @staticmethod
    def _line(item: Item, source) -> dict:
        return {
            "item_id": item.id,
            "title": item.title,
            "category": item.category,
            "kind": item.kind,
            "unit": item.unit,
            "price": item.price,
            "price_text": rupees(item.price),
            "qty": source.qty,
            "date": source.date,
            "nights": source.nights,
            "amount": item.price * source.qty * source.nights,
            "amount_text": rupees(item.price * source.qty * source.nights),
        }

    async def _validated(self, s, line: dict) -> dict:
        item = await s.get(Item, str(line.get("item_id", "")))
        if item is None:
            raise CommerceError(
                f"There is no item with id {line.get('item_id')!r}. Search first."
            )
        qty, nights = int(line.get("qty") or 1), int(line.get("nights") or 1)
        day = line.get("date") or ""
        if not 1 <= qty <= 50:
            raise CommerceError("Quantity must be between 1 and 50.")
        if item.kind == "product":
            day, nights = "", 1
        else:
            try:
                when = date.fromisoformat(day)
            except ValueError:
                raise CommerceError(f"{item.title} needs a date (YYYY-MM-DD).")
            if not today() <= when <= today() + timedelta(days=365):
                raise CommerceError("The date must be within the next 12 months.")
            day = when.isoformat()
            if item.category != "hotels":
                nights = 1
            elif not 1 <= nights <= 30:
                raise CommerceError("A stay must be between 1 and 30 nights.")
        source = CartLine(item_id=item.id, qty=qty, date=day, nights=nights)
        return self._line(item, source)

    # ---- orders ----

    async def create_order(
        self,
        user_id: str,
        lines: list[dict] | None,
        details: dict,
        idem_key: str,
        conversation_id: str | None = None,
        quote_seconds: int | None = None,
    ) -> dict:
        """Create an order that waits for approval. Uses the cart if no lines."""
        from_cart = not lines
        if from_cart:
            lines = (await self.cart(user_id))["lines"]
        if not lines:
            raise CommerceError("The cart is empty.")
        if len(lines) > 30:
            raise CommerceError("An order can have at most 30 lines.")

        async with self.db.write() as s:
            same = await s.scalar(
                select(Order).where(
                    Order.user_id == user_id, Order.idem_key == idem_key
                )
            )
            if same:
                return order_dict(same)
            user = await s.get(User, user_id)
            clean = [await self._validated(s, line) for line in lines]
            contact = {
                key: str(details.get(key) or getattr(user, key) or "").strip()[:500]
                for key in ("name", "phone", "address")
            }
            contact["notes"] = str(details.get("notes") or "")[:500]
            if not contact["name"]:
                raise CommerceError("A name is needed for the order.")
            if not contact["address"] and any(c["kind"] == "product" for c in clean):
                raise CommerceError("A delivery address is needed for this order.")
            order = Order(
                user_id=user_id,
                conversation_id=conversation_id,
                idem_key=idem_key,
                status="awaiting_approval",
                lines=clean,
                total=sum(line["amount"] for line in clean),
                details=contact,
                from_cart=from_cart,
                provider=self.provider.name,
                expires_at=now() + (quote_seconds or QUOTE_SECONDS),
            )
            s.add(order)
            await s.flush()
            return order_dict(order)

    async def approve(self, user_id: str, order_id: str, by: str = "user") -> dict:
        """Approve and place an order. Safe to call twice; only one call wins."""
        async with self.db.write() as s:
            order = await self._own(s, user_id, order_id)
            if order.status != "awaiting_approval":
                return order_dict(order)
            problem = await self._quote_problem(s, order)
            if problem:
                order.status, order.error, order.updated_at = "expired", problem, now()
                return order_dict(order)
            spend_day = ""
            if by == "autopay":
                spend_day = await self._spend(s, user_id, order.total)
            won = await s.execute(
                update(Order)
                .where(Order.id == order_id, Order.status == "awaiting_approval")
                .values(
                    status="processing",
                    approved_by=by,
                    spend_day=spend_day,
                    updated_at=now(),
                )
            )
            if won.rowcount != 1:
                # Rolls the spend back as well.
                raise CommerceError("This order was just handled somewhere else.")
            s.add(
                Audit(
                    user_id=user_id,
                    action="order.approved",
                    data={"order": order_id, "by": by, "total": order.total},
                )
            )
        await self._fulfil(order_id)
        return await self.get(user_id, order_id)

    async def _quote_problem(self, s, order: Order) -> str:
        if order.expires_at < now():
            return "This quote expired. Ask for a new one."
        for line in order.lines:
            item = await s.get(Item, line["item_id"])
            if item is None or item.price != line["price"]:
                return f"The price of {line['title']} changed. Ask for a new quote."
        return ""

    async def _spend(self, s, user_id: str, amount: int) -> str:
        """Count an amount against the autopay limits, or refuse it."""
        user = await s.get(User, user_id, populate_existing=True)
        if not user.autopay or amount > user.limit_per_order:
            raise CommerceError("This is outside the autopay limit.")
        day = today().isoformat()
        if await s.get(SpendDay, (user_id, day)) is None:
            s.add(SpendDay(user_id=user_id, day=day, spent=0))
            await s.flush()
        counted = await s.execute(
            update(SpendDay)
            .where(
                SpendDay.user_id == user_id,
                SpendDay.day == day,
                SpendDay.spent + amount <= user.limit_per_day,
            )
            .values(spent=SpendDay.spent + amount)
        )
        if counted.rowcount != 1:
            raise CommerceError("This would go over today's autopay limit.")
        return day

    async def _fulfil(self, order_id: str):
        async with self.db.read() as s:
            order = await s.get(Order, order_id)
        if order is None or order.status != "processing":
            return
        try:
            ref = await self.provider.book(order)
        except CommerceError as exc:
            await self._fail(order, str(exc))
            return
        except Exception:
            # Unknown outcome: stay in `processing` so recovery asks again.
            log.exception("Booking order %s did not finish", order_id)
            return
        async with self.db.write() as s:
            done = await s.execute(
                update(Order)
                .where(Order.id == order_id, Order.status == "processing")
                .values(status="confirmed", provider_ref=ref, updated_at=now())
            )
            if done.rowcount == 1 and order.from_cart:
                for line in order.lines:
                    await s.execute(
                        delete(CartLine).where(
                            CartLine.user_id == order.user_id,
                            CartLine.item_id == line["item_id"],
                            CartLine.date == line["date"],
                        )
                    )

    async def _fail(self, order: Order, reason: str):
        async with self.db.write() as s:
            failed = await s.execute(
                update(Order)
                .where(Order.id == order.id, Order.status == "processing")
                .values(status="failed", error=reason, updated_at=now())
            )
            if failed.rowcount == 1 and order.spend_day:
                await s.execute(
                    update(SpendDay)
                    .where(
                        SpendDay.user_id == order.user_id,
                        SpendDay.day == order.spend_day,
                    )
                    .values(spent=SpendDay.spent - order.total)
                )

    async def cancel(self, user_id: str, order_id: str) -> dict:
        async with self.db.write() as s:
            await self._own(s, user_id, order_id)
            await s.execute(
                update(Order)
                .where(Order.id == order_id, Order.status == "awaiting_approval")
                .values(status="cancelled", updated_at=now())
            )
            started = await s.execute(
                update(Order)
                .where(Order.id == order_id, Order.status == "confirmed")
                .values(status="cancelling", updated_at=now())
            )
            s.add(
                Audit(
                    user_id=user_id, action="order.cancelled", data={"order": order_id}
                )
            )
        if started.rowcount == 1:
            await self._finish_cancel(order_id)
        return await self.get(user_id, order_id)

    async def _finish_cancel(self, order_id: str):
        async with self.db.read() as s:
            order = await s.get(Order, order_id)
        try:
            await self.provider.cancel(order)
        except Exception:
            log.exception("Cancelling order %s did not finish", order_id)
            return
        async with self.db.write() as s:
            await s.execute(
                update(Order)
                .where(Order.id == order_id, Order.status == "cancelling")
                .values(status="cancelled", updated_at=now())
            )

    async def recover(self):
        """Finish orders interrupted by a crash, and expire old quotes."""
        async with self.db.write() as s:
            await s.execute(
                update(Order)
                .where(Order.status == "awaiting_approval", Order.expires_at < now())
                .values(status="expired", updated_at=now())
            )
        async with self.db.read() as s:
            rows = await s.execute(
                select(Order.id, Order.status).where(
                    Order.status.in_(["processing", "cancelling"]),
                    Order.updated_at < now() - STUCK_SECONDS,
                )
            )
            stuck = rows.all()
        for order_id, status in stuck:
            if status == "processing":
                await self._fulfil(order_id)
            else:
                await self._finish_cancel(order_id)

    async def _own(self, s, user_id: str, order_id: str) -> Order:
        order = await s.get(Order, order_id)
        if order is None or order.user_id != user_id:
            raise CommerceError("Order not found.")
        return order

    async def get(self, user_id: str, order_id: str) -> dict:
        async with self.db.read() as s:
            return order_dict(await self._own(s, user_id, order_id))

    async def orders(self, user_id: str, limit: int = 50) -> list[dict]:
        async with self.db.read() as s:
            rows = await s.scalars(
                select(Order)
                .where(Order.user_id == user_id)
                .order_by(Order.created_at.desc())
                .limit(limit)
            )
            return [order_dict(o) for o in rows]

    async def spent_today(self, user_id: str) -> int:
        async with self.db.read() as s:
            return (
                await s.scalar(
                    select(func.sum(SpendDay.spent)).where(
                        SpendDay.user_id == user_id,
                        SpendDay.day == today().isoformat(),
                    )
                )
                or 0
            )
