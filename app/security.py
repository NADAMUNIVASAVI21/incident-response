import hmac
from typing import Optional

from fastapi import Header, HTTPException, Query, status

from .config import settings


def _eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def require_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    if not x_api_key or not _eq(x_api_key, settings.api_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or invalid X-API-Key")


def require_webhook_token(
    x_webhook_token: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
) -> None:
    supplied = x_webhook_token or token
    if not supplied or not _eq(supplied, settings.webhook_token):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Missing or invalid X-Webhook-Token (or ?token=)"
        )
