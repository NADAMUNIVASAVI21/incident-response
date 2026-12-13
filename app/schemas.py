from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class AlertIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    severity: Optional[str] = None  # critical|high|medium|low|sev1..sev4|p1..p4
    service: str = "unknown"
    source: str = "api"
    fingerprint: Optional[str] = None
    status: str = "firing"  # firing|resolved


class NoteIn(BaseModel):
    message: str = Field(min_length=1)
    author: str = "api"


class AssignIn(BaseModel):
    assignee: str = Field(min_length=1)


class ActorIn(BaseModel):
    by: str = "api"


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ts: datetime
    kind: str
    message: str


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str
    source: str
    service: str
    severity: str
    status: str
    fingerprint: str
    alert_count: int
    assignee: Optional[str]
    escalation_level: int
    created_at: datetime
    updated_at: datetime
    acknowledged_at: Optional[datetime]
    resolved_at: Optional[datetime]


class IncidentDetail(IncidentOut):
    events: list[EventOut] = []
