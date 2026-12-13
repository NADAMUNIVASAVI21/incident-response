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


async def _start_database_and_escalation() -> None:
    """Create tables (retrying until the DB is reachable), then run escalation."""
    while not await asyncio.to_thread(init_db, 3, 3.0):
        log.error(
            "Database unreachable (host=%s). Check DATABASE_URL and Railway private networking. "
            "Retrying in 15s.",
            engine.url.host,
        )
        await asyncio.sleep(15)

    log.info("Database ready (%s)", engine.dialect.name)

    if settings.escalation_enabled:
        await escalation_loop()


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

    task = asyncio.create_task(_start_database_and_escalation())
    yield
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
