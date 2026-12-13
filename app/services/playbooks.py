"""Playbook engine: YAML-defined automation that runs when an incident opens."""
import fnmatch
import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

from ..config import settings
from ..database import SessionLocal
from ..models import Incident
from .incidents import add_event, incident_context
from .notifier import send_notification

log = logging.getLogger("playbooks")


class _Safe(dict):
    def __missing__(self, key):  # leave unknown {placeholders} untouched
        return "{" + key + "}"


def render(value: Any, ctx: dict) -> Any:
    """Expand ${ENV_VARS} and {incident_fields} in strings, recursively."""
    if isinstance(value, str):
        value = os.path.expandvars(value)
        try:
            return value.format_map(_Safe(ctx))
        except (ValueError, KeyError, IndexError):
            return value
    if isinstance(value, dict):
        return {k: render(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, ctx) for v in value]
    return value


def load_playbooks() -> list[dict]:
    folder = Path(settings.playbook_dir)
    if not folder.is_absolute():
        folder = Path(__file__).resolve().parents[2] / folder
    books: list[dict] = []
    for f in sorted(list(folder.glob("*.yaml")) + list(folder.glob("*.yml"))):
        try:
            data = yaml.safe_load(f.read_text()) or {}
            books.extend(data.get("playbooks", []))
        except Exception as exc:
            log.error("Could not load %s: %s", f, exc)
    return [b for b in books if b.get("enabled", True)]


def _as_list(v: Any) -> list:
    return v if isinstance(v, list) else [v]


def matches(book: dict, ctx: dict) -> bool:
    m = book.get("match") or {}
    if "severity" in m and ctx["severity"] not in [str(s).lower() for s in _as_list(m["severity"])]:
        return False
    if "service" in m and not any(
        fnmatch.fnmatch(ctx["service"].lower(), str(p).lower()) for p in _as_list(m["service"])
    ):
        return False
    if "source" in m and ctx["source"].lower() not in [str(s).lower() for s in _as_list(m["source"])]:
        return False
    if "title_contains" in m:
        t = ctx["title"].lower()
        if not any(str(p).lower() in t for p in _as_list(m["title_contains"])):
            return False
    return True


def _run_step(step: dict, ctx: dict) -> tuple[bool, str]:
    kind = step.get("type")
    step = render(step, ctx)

    if kind == "notify":
        return True, "; ".join(send_notification(step["message"], ctx))

    if kind == "note":
        return True, step["message"]

    if kind == "http":
        if "${" in step.get("url", ""):
            return False, "skipped: URL contains an unset environment variable"
        r = httpx.request(
            step.get("method", "POST").upper(),
            step["url"],
            json=step.get("json"),
            headers=step.get("headers"),
            timeout=step.get("timeout", 15),
        )
        expected = step.get("expect_status")
        ok = r.status_code in expected if expected else r.is_success
        return ok, f"HTTP {r.status_code} from {step['url']}"

    if kind == "healthcheck":
        if "${" in step.get("url", ""):
            return False, "skipped: URL contains an unset environment variable"
        expected = step.get("expect_status", [200])
        expected = expected if isinstance(expected, list) else [expected]
        retries, delay = int(step.get("retries", 3)), float(step.get("delay", 2))
        last = "no attempt"
        for attempt in range(1, retries + 1):
            try:
                r = httpx.get(step["url"], timeout=step.get("timeout", 10))
                last = f"HTTP {r.status_code}"
                if r.status_code in expected:
                    return True, f"healthy ({last}) after {attempt} attempt(s)"
            except Exception as exc:
                last = exc.__class__.__name__
            if attempt < retries:
                time.sleep(delay)
        return False, f"unhealthy after {retries} attempt(s): {last}"

    return False, f"unknown step type: {kind!r}"


def run_matching_playbooks(incident_id: int) -> None:
    """Runs in a background task with its own DB session."""
    db = SessionLocal()
    try:
        inc = db.get(Incident, incident_id)
        if not inc:
            return
        ctx = incident_context(inc)
        for book in load_playbooks():
            if not matches(book, ctx):
                continue
            add_event(db, inc, "playbook", f"Playbook started: {book.get('name', 'unnamed')}")
            db.commit()
            for i, step in enumerate(book.get("steps", []), 1):
                try:
                    ok, detail = _run_step(step, ctx)
                except Exception as exc:
                    ok, detail = False, f"error: {exc.__class__.__name__}: {exc}"
                kind = "note" if step.get("type") == "note" else "playbook"
                label = f"[{book.get('name')}] step {i} ({step.get('type')}) {'OK' if ok else 'FAILED'}: {detail}"
                add_event(db, inc, kind, label)
                db.commit()
                if not ok and step.get("stop_on_failure"):
                    add_event(db, inc, "playbook", f"Playbook {book.get('name')} halted at step {i}")
                    db.commit()
                    break
    finally:
        db.close()


def announce_and_run(incident_id: int) -> None:
    """Background entrypoint for brand-new incidents: announce, then run playbooks."""
    db = SessionLocal()
    try:
        inc = db.get(Incident, incident_id)
        if not inc:
            return
        text = f"[{inc.severity.upper()}] #{inc.id} {inc.title} (service: {inc.service}, source: {inc.source})"
        results = send_notification(text, incident_context(inc))
        add_event(db, inc, "notify", f"Announced: {'; '.join(results)}")
        db.commit()
    finally:
        db.close()
    run_matching_playbooks(incident_id)
