import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from .config import settings
from .database import engine, init_db
from .routers import incidents, webhooks
from .services.escalation import escalation_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

STATIC = Path(__file__).parent / "static"


async def _db_init_until_ready() -> None:
    """Keep trying to create tables until the database is reachable (never crashes the app)."""
    while True:
        if await asyncio.to_thread(init_db, 3, 3.0):
            log.info("Database ready (%s)", engine.dialect.name)
            return
        log.error(
            "Database unreachable (host=%s). Check DATABASE_URL and Railway private networking. "
            "Retrying in 15s.",
            engine.url.host,
        )
        await asyncio.sleep(15)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.api_key == "change-me":
        log.warning("API_KEY is still the default 'change-me' - set a real secret before going live!")
    if engine.dialect.name == "sqlite":
        log.warning(
            "Using SQLite (DATABASE_URL is empty or not set). Data is lost on every redeploy "
            "on hosts like Railway - set DATABASE_URL to your PostgreSQL connection string."
        )
    else:
        log.info("Database: %s at host %s", engine.dialect.name, engine.url.host)

    db_task = asyncio.create_task(_db_init_until_ready())
    esc_task = asyncio.create_task(escalation_loop()) if settings.escalation_enabled else None
    yield
    for task in (db_task, esc_task):
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="Incident Response Automation", version="1.0.0", lifespan=lifespan)
app.include_router(webhooks.router)
app.include_router(incidents.router)


@app.get("/health", tags=["system"])
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "database": "unreachable",
                "hint": "Check DATABASE_URL and Railway private networking; see deploy logs.",
            },
        )
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC / "index.html")
