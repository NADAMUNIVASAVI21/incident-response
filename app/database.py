import logging
import time

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


def _normalize(url: str) -> str:
    # Some providers hand out postgres://, SQLAlchemy needs postgresql://
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


DATABASE_URL = _normalize(settings.database_url)
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


log = logging.getLogger("database")


def init_db(retries: int = 1, delay: float = 3.0) -> bool:
    """Create tables. Returns False (instead of crashing) if the database is unreachable."""
    for attempt in range(1, retries + 1):
        try:
            Base.metadata.create_all(engine)
            return True
        except Exception as exc:
            first_line = (str(exc).splitlines() or [""])[0]
            log.error("Database init failed (attempt %s/%s): %s", attempt, retries, first_line)
            if attempt < retries:
                time.sleep(delay)
    return False
