"""Turns an incoming alert into a severity: sev1 (worst) .. sev4 (informational)."""
from typing import Optional

from ..config import settings

_HINTS = {
    "sev1": {"sev1", "p1", "critical", "page", "fatal", "emergency", "urgent"},
    "sev2": {"sev2", "p2", "high", "error", "major"},
    "sev3": {"sev3", "p3", "medium", "warning", "warn", "moderate"},
    "sev4": {"sev4", "p4", "low", "info", "informational", "minor", "notice"},
}
_CRITICAL_WORDS = ("outage", "is down", "data loss", "breach", "unavailable", "database down", "db down", "server down", "service down", "site down", "corruption")
_HIGH_WORDS = ("5xx", "error rate", "timeout", "timed out", "latency", "crashloop", "oom", "disk full")


def rank(sev: str) -> int:
    return int(sev[3:])


def _from_hint(hint: Optional[str]) -> Optional[str]:
    if not hint:
        return None
    h = hint.strip().lower()
    for sev, names in _HINTS.items():
        if h in names:
            return sev
    return None


def classify(title: str, description: str = "", service: str = "", hint: Optional[str] = None) -> str:
    sev = _from_hint(hint) or "sev3"
    text = f"{title} {description}".lower()

    if any(w in text for w in _CRITICAL_WORDS):
        sev = "sev1"
    elif any(w in text for w in _HIGH_WORDS) and rank(sev) > 2:
        sev = "sev2"

    # Alerts on business-critical services are bumped one level (but never above sev1)
    if service and service.lower() in settings.critical_services and rank(sev) > 1:
        sev = f"sev{rank(sev) - 1}"
    return sev
