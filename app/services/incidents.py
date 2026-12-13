import hashlib
from collections import Counter
from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Incident, TimelineEvent, as_utc, utcnow
from ..schemas import AlertIn
from .classifier import classify, rank


def make_fingerprint(source: str, service: str, title: str) -> str:
    return hashlib.sha256(f"{source}|{service}|{title}".lower().encode()).hexdigest()


def add_event(db: Session, incident: Incident, kind: str, message: str) -> None:
    db.add(TimelineEvent(incident_id=incident.id, kind=kind, message=message))


def get_or_none(db: Session, incident_id: int) -> Optional[Incident]:
    return db.get(Incident, incident_id)


def ingest_alert(db: Session, data: AlertIn) -> tuple[Optional[Incident], str]:
    """Create, deduplicate or auto-resolve. Returns (incident, action)."""
    fp = data.fingerprint or make_fingerprint(data.source, data.service, data.title)
    existing = db.scalars(
        select(Incident)
        .where(Incident.fingerprint == fp, Incident.status != "resolved")
        .order_by(Incident.id.desc())
    ).first()

    if data.status.lower() == "resolved":
        if existing:
            resolve(db, existing, by=f"{data.source} (auto)", note="Alert source reported recovery")
            return existing, "resolved"
        return None, "ignored"

    sev = classify(data.title, data.description, data.service, data.severity)

    if existing:
        existing.alert_count += 1
        existing.updated_at = utcnow()
        msg = f"Duplicate alert received (count={existing.alert_count})"
        if rank(sev) < rank(existing.severity):
            msg += f"; severity raised {existing.severity} -> {sev}"
            existing.severity = sev
        add_event(db, existing, "alert", msg)
        db.commit()
        return existing, "deduplicated"

    inc = Incident(
        title=data.title,
        description=data.description,
        source=data.source,
        service=data.service,
        severity=sev,
        fingerprint=fp,
    )
    db.add(inc)
    db.flush()
    add_event(db, inc, "created", f"Incident opened from {data.source}: {sev}, service={data.service}")
    db.commit()
    return inc, "created"


def acknowledge(db: Session, inc: Incident, by: str) -> Incident:
    if inc.status == "resolved":
        raise ValueError("Incident is already resolved")
    if inc.status != "acknowledged":
        inc.status = "acknowledged"
        inc.acknowledged_at = utcnow()
        inc.updated_at = utcnow()
        if not inc.assignee:
            inc.assignee = by
        add_event(db, inc, "ack", f"Acknowledged by {by}")
        db.commit()
    return inc


def resolve(db: Session, inc: Incident, by: str, note: str = "") -> Incident:
    if inc.status != "resolved":
        inc.status = "resolved"
        inc.resolved_at = utcnow()
        inc.updated_at = utcnow()
        add_event(db, inc, "resolve", f"Resolved by {by}" + (f": {note}" if note else ""))
        db.commit()
    return inc


def add_note(db: Session, inc: Incident, author: str, message: str) -> None:
    inc.updated_at = utcnow()
    add_event(db, inc, "note", f"{author}: {message}")
    db.commit()


def assign(db: Session, inc: Incident, assignee: str) -> None:
    inc.assignee = assignee
    inc.updated_at = utcnow()
    add_event(db, inc, "assign", f"Assigned to {assignee}")
    db.commit()


def incident_context(inc: Incident) -> dict:
    return {
        "id": inc.id,
        "title": inc.title,
        "description": inc.description,
        "severity": inc.severity,
        "service": inc.service,
        "source": inc.source,
        "status": inc.status,
    }


def _minutes(a: Optional[datetime], b: Optional[datetime]) -> Optional[float]:
    a, b = as_utc(a), as_utc(b)
    if a is None or b is None:
        return None
    return (b - a).total_seconds() / 60


def compute_stats(db: Session) -> dict:
    incidents = db.scalars(select(Incident)).all()
    by_status = Counter(i.status for i in incidents)
    open_by_sev = Counter(i.severity for i in incidents if i.status != "resolved")
    mtta = [m for i in incidents if (m := _minutes(i.created_at, i.acknowledged_at)) is not None]
    mttr = [m for i in incidents if (m := _minutes(i.created_at, i.resolved_at)) is not None]
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else None  # noqa: E731
    return {
        "total": len(incidents),
        "by_status": {s: by_status.get(s, 0) for s in ("open", "acknowledged", "resolved")},
        "open_by_severity": {s: open_by_sev.get(s, 0) for s in ("sev1", "sev2", "sev3", "sev4")},
        "mtta_minutes": avg(mtta),
        "mttr_minutes": avg(mttr),
    }
