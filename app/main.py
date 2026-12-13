import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from sqlalchemy import text

from .config import settings
from .database import Base, engine
from .routers import incidents, webhooks
from .services.escalation import escalation_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    if engine.dialect.name == "sqlite":
        log.warning(
            "Using SQLite (DATABASE_URL is empty or not set). Data is lost on every redeploy "
            "on hosts like Railway - set DATABASE_URL to your PostgreSQL connection string."
        )
    else:
        log.info("Connected to %s database", engine.dialect.name)
    if settings.api_key == "change-me":
        log.warning("API_KEY is still the default 'change-me' - set a real secret before going live!")
    task = asyncio.create_task(escalation_loop()) if settings.escalation_enabled else None
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Incident Response Automation", version="1.0.0", lifespan=lifespan)
app.include_router(webhooks.router)
app.include_router(incidents.router)


@app.get("/health", tags=["system"])
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC / "index.html")
