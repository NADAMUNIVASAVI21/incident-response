from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Incident
from ..schemas import ActorIn, AlertIn, AssignIn, IncidentDetail, IncidentOut, NoteIn
from ..security import require_api_key
from ..services import incidents as svc
from ..services.playbooks import announce_and_run, load_playbooks, run_matching_playbooks

router = APIRouter(prefix="/api", tags=["incidents"], dependencies=[Depends(require_api_key)])


def _get(db: Session, incident_id: int) -> Incident:
    inc = svc.get_or_none(db, incident_id)
    if not inc:
        raise HTTPException(404, "Incident not found")
    return inc


@router.get("/incidents", response_model=list[IncidentOut])
def list_incidents(
    status: Optional[str] = Query(None, pattern="^(open|acknowledged|resolved|active)$"),
    severity: Optional[str] = Query(None, pattern="^sev[1-4]$"),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    q = select(Incident).order_by(Incident.id.desc()).limit(limit)
    if status == "active":
        q = q.where(Incident.status != "resolved")
    elif status:
        q = q.where(Incident.status == status)
    if severity:
        q = q.where(Incident.severity == severity)
    return db.scalars(q).all()


@router.post("/incidents", response_model=IncidentDetail, status_code=201)
def create_incident(alert: AlertIn, bg: BackgroundTasks, db: Session = Depends(get_db)):
    alert.source = alert.source if alert.source != "api" else "manual"
    alert.status = "firing"
    inc, action = svc.ingest_alert(db, alert)
    if action == "created":
        bg.add_task(announce_and_run, inc.id)
    db.refresh(inc)
    return inc


@router.get("/incidents/{incident_id}", response_model=IncidentDetail)
def get_incident(incident_id: int, db: Session = Depends(get_db)):
    return _get(db, incident_id)


@router.post("/incidents/{incident_id}/ack", response_model=IncidentOut)
def ack(incident_id: int, body: ActorIn = ActorIn(), db: Session = Depends(get_db)):
    inc = _get(db, incident_id)
    try:
        return svc.acknowledge(db, inc, body.by)
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.post("/incidents/{incident_id}/resolve", response_model=IncidentOut)
def resolve(incident_id: int, body: ActorIn = ActorIn(), db: Session = Depends(get_db)):
    return svc.resolve(db, _get(db, incident_id), body.by)


@router.post("/incidents/{incident_id}/notes", response_model=IncidentDetail)
def add_note(incident_id: int, body: NoteIn, db: Session = Depends(get_db)):
    inc = _get(db, incident_id)
    svc.add_note(db, inc, body.author, body.message)
    db.refresh(inc)
    return inc


@router.post("/incidents/{incident_id}/assign", response_model=IncidentOut)
def assign(incident_id: int, body: AssignIn, db: Session = Depends(get_db)):
    inc = _get(db, incident_id)
    svc.assign(db, inc, body.assignee)
    return inc


@router.post("/incidents/{incident_id}/run-playbook", status_code=202)
def run_playbook(incident_id: int, bg: BackgroundTasks, db: Session = Depends(get_db)):
    _get(db, incident_id)
    bg.add_task(run_matching_playbooks, incident_id)
    return {"status": "queued"}


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    return svc.compute_stats(db)


@router.get("/playbooks")
def playbooks():
    return [
        {"name": b.get("name"), "description": b.get("description", ""), "match": b.get("match", {})}
        for b in load_playbooks()
    ]
