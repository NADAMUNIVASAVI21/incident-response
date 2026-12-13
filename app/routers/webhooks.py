from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..schemas import AlertIn
from ..security import require_webhook_token
from ..services import incidents as svc
from ..services.playbooks import announce_and_run

router = APIRouter(prefix="/webhooks", tags=["webhooks"], dependencies=[Depends(require_webhook_token)])


def _handle(db: Session, bg: BackgroundTasks, alert: AlertIn) -> dict:
    inc, action = svc.ingest_alert(db, alert)
    if action == "created" and inc:
        bg.add_task(announce_and_run, inc.id)
    return {"action": action, "incident_id": inc.id if inc else None, "severity": inc.severity if inc else None}


@router.post("/generic")
def generic(alert: AlertIn, bg: BackgroundTasks, db: Session = Depends(get_db)):
    """Any system can POST {title, description?, severity?, service?, source?, fingerprint?, status?}."""
    return _handle(db, bg, alert)


@router.post("/alertmanager")
def alertmanager(payload: dict[str, Any], bg: BackgroundTasks, db: Session = Depends(get_db)):
    """Prometheus Alertmanager webhook receiver format."""
    results = []
    for a in payload.get("alerts", []):
        labels, ann = a.get("labels", {}), a.get("annotations", {})
        alert = AlertIn(
            title=labels.get("alertname") or ann.get("summary") or "Alertmanager alert",
            description=ann.get("description") or ann.get("summary") or "",
            severity=labels.get("severity"),
            service=labels.get("service") or labels.get("job") or labels.get("instance") or "unknown",
            source="alertmanager",
            fingerprint=a.get("fingerprint"),
            status="resolved" if a.get("status") == "resolved" else "firing",
        )
        results.append(_handle(db, bg, alert))
    return {"processed": len(results), "results": results}
