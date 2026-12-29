"""Tables and database access.

SQLite is the zero-setup default and PostgreSQL is used by setting DATABASE_URL.
Anything that must be race-free (stock, spending limits, leases, order states) is
written as a conditional UPDATE, which is atomic on both databases.

Times are Unix seconds and money is an integer number of paise.
"""

import asyncio
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    inspect,
    text,
)
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

now = time.time


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    type_annotation_map = {
        dict: JSON,
        list: JSON,
        str: Text,
        float: Float(53),
        int: BigInteger,
        bool: Boolean,
    }


def pk():
    return mapped_column(String(32), primary_key=True, default=new_id)


def fk(target: str, **kw):
    kw.setdefault("index", True)
    return mapped_column(String(32), ForeignKey(target, ondelete="CASCADE"), **kw)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = pk()
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str]
    name: Mapped[str] = mapped_column(default="")
    phone: Mapped[str] = mapped_column(default="")
    address: Mapped[str] = mapped_column(default="")
    instructions: Mapped[str] = mapped_column(default="")
    style: Mapped[str | None] = mapped_column(String(20))  # a key of styles.STYLES
    auto_memory: Mapped[bool | None]  # None means on
    shield: Mapped[bool | None]  # hides private details from models; None means on
    plan: Mapped[str | None] = mapped_column(String(40))  # None means the first one
    suspended: Mapped[bool | None]
    totp: Mapped[str | None]  # the authenticator secret, encrypted; None means off
    totp_used: Mapped[int | None]  # the last code's time step, so none works twice
    recovery: Mapped[list | None]  # hashes of the recovery codes that are left
    google_sub: Mapped[str | None] = mapped_column(String(255), index=True)
    autopay: Mapped[bool] = mapped_column(default=False)
    limit_per_order: Mapped[int] = mapped_column(default=0)
    limit_per_day: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[float] = mapped_column(default=now)


class Session(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = fk("users.id")
    expires_at: Mapped[float]


class PasswordReset(Base):
    __tablename__ = "password_resets"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = fk("users.id")
    expires_at: Mapped[float]


class ApiToken(Base):
    __tablename__ = "api_tokens"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str]
    created_at: Mapped[float] = mapped_column(default=now)


class Project(Base):
    """A folder of chats that share files and instructions."""

    __tablename__ = "projects"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    name: Mapped[str]
    instructions: Mapped[str] = mapped_column(default="")
    created_at: Mapped[float] = mapped_column(default=now)
    updated_at: Mapped[float] = mapped_column(default=now)


class Prompt(Base):
    __tablename__ = "prompts"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    title: Mapped[str]
    text: Mapped[str]
    created_at: Mapped[float] = mapped_column(default=now)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conv_user_updated", "user_id", "updated_at"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id", index=False)
    # Added later, so without a foreign key: deleting a project clears it in code.
    project_id: Mapped[str | None] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(default="New chat")
    pinned: Mapped[bool] = mapped_column(default=False)
    archived: Mapped[bool] = mapped_column(default=False)
    summary: Mapped[str] = mapped_column(default="")
    summary_upto: Mapped[int] = mapped_column(default=0)
    # True once content the user did not write (web, files, MCP) has been read.
    tainted: Mapped[bool] = mapped_column(default=False)
    share_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    share_upto: Mapped[int] = mapped_column(default=0)
    # Lease: only one run at a time may write to a conversation.
    busy_token: Mapped[str] = mapped_column(default="")
    busy_until: Mapped[float] = mapped_column(default=0)
    stop_requested: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[float] = mapped_column(default=now)
    updated_at: Mapped[float] = mapped_column(default=now)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("conversation_id", "seq"),)
    id: Mapped[str] = pk()
    conversation_id: Mapped[str] = fk("conversations.id", index=False)
    seq: Mapped[int]
    role: Mapped[str] = mapped_column(String(16))  # user | assistant | note
    content: Mapped[str] = mapped_column(default="")
    files: Mapped[list] = mapped_column(default=list)
    meta: Mapped[dict] = mapped_column(default=dict)
    feedback: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[float] = mapped_column(default=now)


class File(Base):
    __tablename__ = "files"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    # Belongs to a chat or a project. With neither it is in the knowledge base,
    # which every chat can read.
    conversation_id: Mapped[str | None] = fk("conversations.id", nullable=True)
    project_id: Mapped[str | None] = mapped_column(String(32), index=True)
    name: Mapped[str]
    mime: Mapped[str]
    kind: Mapped[str] = mapped_column(String(16))  # image | document
    size: Mapped[int]
    created_at: Mapped[float] = mapped_column(default=now)


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[str] = pk()
    file_id: Mapped[str] = fk("files.id")
    ord: Mapped[int] = mapped_column(Integer)
    text: Mapped[str]


class Memory(Base):
    __tablename__ = "memories"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    text: Mapped[str]
    # Inactive = suggested while reading untrusted content; the user must keep it.
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[float] = mapped_column(default=now)


class Item(Base):
    __tablename__ = "items"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # product | booking
    title: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    price: Mapped[int]
    unit: Mapped[str] = mapped_column(default="each")
    capacity: Mapped[int]
    rating: Mapped[float] = mapped_column(default=4.0)
    attrs: Mapped[dict] = mapped_column(default=dict)


class Slot(Base):
    """Units sold per item and date (products use an empty date)."""

    __tablename__ = "slots"
    item_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    date: Mapped[str] = mapped_column(String(10), primary_key=True)
    used: Mapped[int] = mapped_column(default=0)


class CartLine(Base):
    __tablename__ = "cart_lines"
    user_id: Mapped[str] = fk("users.id", primary_key=True, index=False)
    item_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    date: Mapped[str] = mapped_column(String(10), primary_key=True, default="")
    nights: Mapped[int] = mapped_column(default=1)
    qty: Mapped[int]


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("user_id", "idem_key"),
        Index("ix_order_status", "status", "updated_at"),
    )
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    conversation_id: Mapped[str | None] = mapped_column(String(32))
    idem_key: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(24))
    lines: Mapped[list]
    total: Mapped[int]
    details: Mapped[dict] = mapped_column(default=dict)
    from_cart: Mapped[bool] = mapped_column(default=False)
    approved_by: Mapped[str] = mapped_column(default="")  # user | autopay
    spend_day: Mapped[str] = mapped_column(default="")
    provider: Mapped[str] = mapped_column(default="sandbox")
    provider_ref: Mapped[str] = mapped_column(default="")
    error: Mapped[str] = mapped_column(default="")
    created_at: Mapped[float] = mapped_column(default=now)
    updated_at: Mapped[float] = mapped_column(default=now)
    expires_at: Mapped[float]


class Booking(Base):
    """The sandbox provider's own record. One row per order makes it idempotent."""

    __tablename__ = "sandbox_bookings"
    order_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ref: Mapped[str]
    cancelled: Mapped[bool] = mapped_column(default=False)


class SpendDay(Base):
    __tablename__ = "spend_days"
    user_id: Mapped[str] = fk("users.id", primary_key=True, index=False)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    spent: Mapped[int] = mapped_column(default=0)


class McpAction(Base):
    """A state-changing MCP tool call waiting for the user's decision."""

    __tablename__ = "mcp_actions"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    conversation_id: Mapped[str] = fk("conversations.id")
    server: Mapped[str]
    tool: Mapped[str]
    args: Mapped[dict]
    status: Mapped[str] = mapped_column(String(16), default="pending")
    result: Mapped[str] = mapped_column(default="")
    created_at: Mapped[float] = mapped_column(default=now)
    updated_at: Mapped[float] = mapped_column(default=now)


class FlightOffer(Base):
    """A flight found by a search, and what became of it. No passenger details."""

    __tablename__ = "flight_offers"
    id: Mapped[str] = pk()
    search_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = fk("users.id")
    conversation_id: Mapped[str] = fk("conversations.id")
    offer_id: Mapped[str]
    passengers: Mapped[int]
    amount: Mapped[str]
    currency: Mapped[str] = mapped_column(String(3))
    details: Mapped[dict]
    status: Mapped[str] = mapped_column(String(16), default="offered")
    reference: Mapped[str] = mapped_column(default="")
    created_at: Mapped[float] = mapped_column(default=now)
    updated_at: Mapped[float] = mapped_column(default=now)


class ReviewCard(Base):
    """A flashcard in someone's daily review."""

    __tablename__ = "review_cards"
    __table_args__ = (Index("ix_review_user_due", "user_id", "due_at"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id", index=False)
    deck: Mapped[str]
    front: Mapped[str]
    back: Mapped[str]
    step: Mapped[int] = mapped_column(default=0)  # how often it was known in a row
    due_at: Mapped[float] = mapped_column(default=now)


class Usage(Base):
    """Tokens of one model call."""

    __tablename__ = "usage"
    __table_args__ = (Index("ix_usage_user_time", "user_id", "created_at"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id", index=False)
    model: Mapped[str]
    purpose: Mapped[str] = mapped_column(String(16))
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cached_tokens: Mapped[int]
    created_at: Mapped[float] = mapped_column(default=now)


class ApiKey(Base):
    """A user's own key for a model provider, encrypted."""

    __tablename__ = "api_keys"
    __table_args__ = (Index("ix_api_key_owner", "user_id", "provider", unique=True),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id", index=False)
    provider: Mapped[str] = mapped_column(String(16))
    secret: Mapped[str]
    hint: Mapped[str] = mapped_column(String(8))  # its last characters
    model: Mapped[str]
    models: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[float] = mapped_column(default=now)


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (Index("ix_task_due", "status", "next_run"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    conversation_id: Mapped[str] = fk("conversations.id")
    prompt: Mapped[str]
    every_minutes: Mapped[int] = mapped_column(default=0)  # 0 = run once
    next_run: Mapped[float]
    lease_until: Mapped[float] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(16), default="active")
    failures: Mapped[int] = mapped_column(default=0)
    last_run: Mapped[float] = mapped_column(default=0)
    created_at: Mapped[float] = mapped_column(default=now)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    action: Mapped[str]
    data: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[float] = mapped_column(default=now)


def upgrade(conn):
    """Create new tables, and add new columns to tables from an older version.

    Only ever adds. Columns added after the first release must allow NULL.
    """
    Base.metadata.create_all(conn)
    existing = inspect(conn)
    for table in Base.metadata.sorted_tables:
        present = {c["name"] for c in existing.get_columns(table.name)}
        for column in table.columns:
            if column.name not in present:
                kind = column.type.compile(conn.dialect)
                conn.execute(
                    text(f'ALTER TABLE {table.name} ADD COLUMN "{column.name}" {kind}')
                )
        for index in table.indexes:
            index.create(conn, checkfirst=True)


class Database:
    """`read()` for queries, `write()` for transactions. Never nest `write()`."""

    def __init__(self, url: str):
        parsed = make_url(url)
        self.sqlite = parsed.get_backend_name() == "sqlite"
        if self.sqlite:
            Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
            self._reader = self._sqlite_engine(url, "BEGIN")
            # Taking the write lock up front avoids mid-transaction lock failures.
            self._writer = self._sqlite_engine(url, "BEGIN IMMEDIATE")
        else:
            self._reader = self._writer = create_async_engine(
                url, pool_size=10, max_overflow=20, pool_pre_ping=True
            )
        self._read = async_sessionmaker(self._reader, expire_on_commit=False)
        self._write = async_sessionmaker(self._writer, expire_on_commit=False)
        self._write_lock = asyncio.Lock()

    @staticmethod
    def _sqlite_engine(url: str, begin: str):
        engine = create_async_engine(url)

        @event.listens_for(engine.sync_engine, "connect")
        def on_connect(conn, _):
            conn.isolation_level = None
            cur = conn.cursor()
            for pragma in (
                "journal_mode=WAL",
                "synchronous=NORMAL",
                "foreign_keys=ON",
                "busy_timeout=10000",
                "cache_size=-32000",
            ):
                cur.execute(f"PRAGMA {pragma}")
            cur.close()

        @event.listens_for(engine.sync_engine, "begin")
        def on_begin(conn):
            conn.exec_driver_sql(begin)

        return engine

    @asynccontextmanager
    async def read(self):
        async with self._read() as session:
            yield session

    @asynccontextmanager
    async def write(self):
        if self.sqlite:
            async with self._write_lock, self._write() as session, session.begin():
                yield session
        else:
            async with self._write() as session, session.begin():
                yield session

    async def create_tables(self):
        async with self._writer.begin() as conn:
            await conn.run_sync(upgrade)

    async def close(self):
        await self._reader.dispose()
        await self._writer.dispose()
