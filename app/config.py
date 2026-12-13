import os
from dataclasses import dataclass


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
    api_key: str = os.getenv("API_KEY", "change-me")
    webhook_token: str = os.getenv("WEBHOOK_TOKEN") or os.getenv("API_KEY", "change-me")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./incidents.db")
    slack_webhook_url: str = os.getenv("SLACK_WEBHOOK_URL", "")
    generic_webhook_url: str = os.getenv("GENERIC_WEBHOOK_URL", "")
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
    playbook_dir: str = os.getenv("PLAYBOOK_DIR", "playbooks")


settings = Settings()
