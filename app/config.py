import os
from dataclasses import dataclass


def _env(name: str, default: str = "") -> str:
    """Like os.getenv, but an empty/blank value counts as 'not set'."""
    value = (os.getenv(name) or "").strip()
    return value or default


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _list(name: str) -> list[str]:
    return [x.strip().lower() for x in os.getenv(name, "").split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    api_key: str = _env("API_KEY", "change-me")
    webhook_token: str = _env("WEBHOOK_TOKEN") or _env("API_KEY", "change-me")
    database_url: str = _env("DATABASE_URL", "sqlite:///./incidents.db")
    slack_webhook_url: str = _env("SLACK_WEBHOOK_URL")
    generic_webhook_url: str = _env("GENERIC_WEBHOOK_URL")
    critical_services: tuple = tuple(_list("CRITICAL_SERVICES"))
    escalation_enabled: bool = _bool("ESCALATION_ENABLED", True)
    escalation_check_seconds: int = _int("ESCALATION_CHECK_SECONDS", 30)
    escalate_minutes: tuple = (
        ("sev1", _int("ESCALATE_SEV1_MIN", 5)),
        ("sev2", _int("ESCALATE_SEV2_MIN", 15)),
        ("sev3", _int("ESCALATE_SEV3_MIN", 60)),
        ("sev4", _int("ESCALATE_SEV4_MIN", 0)),
    )
    max_escalation_level: int = _int("MAX_ESCALATION_LEVEL", 3)
    playbook_dir: str = _env("PLAYBOOK_DIR", "playbooks")


settings = Settings()
