import logging
from typing import Any

import httpx

from ..config import settings

log = logging.getLogger("notifier")


def send_notification(text: str, incident: dict[str, Any] | None = None) -> list[str]:
    """Send to every configured channel. Returns a list of human-readable results."""
    results: list[str] = []

    if settings.slack_webhook_url:
        results.append(_post("slack", settings.slack_webhook_url, {"text": text}))
    if settings.generic_webhook_url:
        results.append(_post("webhook", settings.generic_webhook_url, {"text": text, "incident": incident}))
    if not results:
        log.info("[notify:log-only] %s", text)
        results.append("log-only (no channels configured)")
    return results


def _post(name: str, url: str, payload: dict) -> str:
    try:
        r = httpx.post(url, json=payload, timeout=10)
        r.raise_for_status()
        return f"{name}: ok"
    except Exception as exc:  # never let a notification failure break incident handling
        log.warning("notify %s failed: %s", name, exc)
        return f"{name}: FAILED ({exc.__class__.__name__})"
