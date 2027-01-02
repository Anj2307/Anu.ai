"""Builds the web application."""

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete

from anu.agent.llm import LLM
from anu.agent.runs import Runs
from anu.api import router
from anu.api.library import router as library_router
from anu.commerce.catalog import seed
from anu.commerce.mcp_hub import McpHub
from anu.commerce.orders import Commerce
from anu.config import Settings, get_settings
from anu.core import logbook
from anu.core.cache import Cache
from anu.core.db import Database, Session, now
from anu.core.limits import Gate
from anu.core.security import SecurityMiddleware
from anu.core.tracing import Tracing
from anu.services import plans, usage
from anu.services.files import Files
from anu.services.worker import Worker

WEB = Path(__file__).parent / "web"


class PageFiles(StaticFiles):
    """Browsers check for a newer version each time, and get "not changed" if there is
    none. Otherwise old and new scripts could mix after an update."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


@dataclass
class Services:
    settings: Settings
    db: Database
    cache: Cache
    files: Files
    llm: LLM
    gate: Gate
    commerce: Commerce
    mcp: McpHub
    tracing: Tracing
    runs: Runs = None


def build_services(settings: Settings, llm=None) -> Services:
    db = Database(settings.database_url)
    cache = Cache(settings.redis_url)
    services = Services(
        settings=settings,
        db=db,
        cache=cache,
        files=Files(
            db,
            settings.data_dir,
            settings.max_user_storage_mb * 1024**2,
            settings.anu_ocr_language,
        ),
        llm=llm or LLM(settings),
        gate=Gate(
            settings.max_concurrent_runs,
            settings.max_queued_runs,
            settings.queue_wait_seconds,
        ),
        commerce=Commerce(db, cache),
        mcp=(
            McpHub.from_file(settings.mcp_config)
            if settings.anu_agent_features
            else McpHub()
        ),
        tracing=Tracing(settings),
    )
    services.runs = Runs(services)
    services.llm.record = partial(usage.record, db)
    return services


def create_app(settings: Settings | None = None, llm=None) -> FastAPI:
    settings = settings or get_settings()
    plans.plans(settings)  # a mistake in ANU_PLANS should show now, not later
    logging.basicConfig(level=logging.INFO)
    logbook.install()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("fontTools").setLevel(logging.WARNING)  # PDF export

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        services = app.state.services = build_services(settings, llm)
        await services.db.create_tables()
        async with services.db.write() as s:
            await s.execute(delete(Session).where(Session.expires_at < now()))
        if settings.anu_agent_features:
            await seed(services.db)
        services.mcp.start()
        worker = Worker(services)
        if settings.anu_worker:
            worker.start()
        yield
        await worker.stop()
        await services.runs.close()
        await services.mcp.stop()
        await asyncio.to_thread(services.tracing.close)
        await services.cache.close()
        await services.db.close()

    app = FastAPI(title="Anu.ai", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(
        SecurityMiddleware, max_body=settings.max_upload_mb * 1024**2 + 100_000
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=4)
    app.include_router(router)
    app.include_router(library_router)
    app.mount("/static", PageFiles(directory=WEB), name="static")

    @app.get("/")
    @app.get("/c/{_id}")
    @app.get("/p/{_id}")
    @app.get("/share/{_id}")
    async def page(_id: str = ""):
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/welcome")
    async def welcome_page():  # what Anu is, for people without an account
        return FileResponse(WEB / "welcome.html", headers={"Cache-Control": "no-cache"})

    @app.get("/admin")
    async def admin_page():  # the data behind it is for the owner only
        return FileResponse(WEB / "admin.html", headers={"Cache-Control": "no-cache"})

    return app
