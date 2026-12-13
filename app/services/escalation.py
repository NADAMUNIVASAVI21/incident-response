"""Escalates incidents nobody has acknowledged within their severity's time limit."""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select

from ..config import settings
from ..database import SessionLocal
from ..models import Incident, as_utc, utcnow
from .incidents import add_event, incident_context
from .notifier import send_notification

log = logging.getLogger("escalation")


def run_escalation_check(now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    limits = {sev: minutes for sev, minutes in settings.escalate_minutes if minutes > 0}
    escalated = 0
    db = SessionLocal()
    try:
        open_incidents = db.scalars(select(Incident).where(Incident.status == "open")).all()
        for inc in open_incidents:
            limit = limits.get(inc.severity)
            if not limit or inc.escalation_level >= settings.max_escalation_level:
                continue
            reference = as_utc(inc.last_escalated_at) or as_utc(inc.created_at)
            if now - reference < timedelta(minutes=limit):
                continue
            inc.escalation_level += 1
            inc.last_escalated_at = now
            text = (
                f"ESCALATION level {inc.escalation_level}: [{inc.severity.upper()}] #{inc.id} "
                f"{inc.title} is still UNACKNOWLEDGED after "
                f"{int((now - as_utc(inc.created_at)).total_seconds() // 60)} min"
            )
            results = send_notification(text, incident_context(inc))
            add_event(db, inc, "escalation", f"Escalated to level {inc.escalation_level}: {'; '.join(results)}")
            db.commit()
            escalated += 1
    finally:
        db.close()
    return escalated


async def escalation_loop() -> None:
    log.info("Escalation loop started (every %ss)", settings.escalation_check_seconds)
    while True:
        try:
            await asyncio.to_thread(run_escalation_check)
        except Exception:
            log.exception("escalation check failed")
        await asyncio.sleep(settings.escalation_check_seconds)
