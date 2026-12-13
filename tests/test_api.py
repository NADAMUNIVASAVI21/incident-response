import os
import tempfile
from datetime import timedelta

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"
os.environ["API_KEY"] = "test-key"
os.environ["WEBHOOK_TOKEN"] = "hook-token"
os.environ["ESCALATION_ENABLED"] = "false"
os.environ["CRITICAL_SERVICES"] = "payments"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.models import utcnow  # noqa: E402
from app.services.escalation import run_escalation_check  # noqa: E402

API = {"X-API-Key": "test-key"}
HOOK = {"X-Webhook-Token": "hook-token"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health_and_dashboard(client):
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/")
    assert r.status_code == 200 and "Incident Desk" in r.text


def test_auth_required(client):
    assert client.get("/api/incidents").status_code == 401
    assert client.post("/webhooks/generic", json={"title": "x"}).status_code == 401
    assert client.post("/webhooks/generic?token=hook-token", json={"title": "q"}).status_code == 200


def test_create_dedupe_and_resolve_via_webhook(client):
    body = {"title": "Checkout API 5xx spike", "service": "checkout", "severity": "warning", "source": "datadog"}
    first = client.post("/webhooks/generic", json=body, headers=HOOK).json()
    assert first["action"] == "created" and first["severity"] == "sev2"  # '5xx' bumps warning -> sev2

    second = client.post("/webhooks/generic", json=body, headers=HOOK).json()
    assert second["action"] == "deduplicated" and second["incident_id"] == first["incident_id"]

    detail = client.get(f"/api/incidents/{first['incident_id']}", headers=API).json()
    assert detail["alert_count"] == 2
    kinds = [e["kind"] for e in detail["events"]]
    assert "created" in kinds and "notify" in kinds and "playbook" in kinds  # background tasks ran

    resolved = client.post("/webhooks/generic", json={**body, "status": "resolved"}, headers=HOOK).json()
    assert resolved["action"] == "resolved"


def test_critical_service_and_keywords(client):
    r = client.post("/webhooks/generic", headers=HOOK,
                    json={"title": "Payments latency", "service": "payments", "severity": "low"}).json()
    assert r["severity"] == "sev1"  # low -> sev3 via 'latency'->sev2, critical service bump -> sev1
    r = client.post("/webhooks/generic", headers=HOOK, json={"title": "Total outage in eu-west"}).json()
    assert r["severity"] == "sev1"


def test_manual_lifecycle(client):
    inc = client.post("/api/incidents", headers=API, json={"title": "Disk filling", "severity": "p3"}).json()
    iid = inc["id"]
    assert client.post(f"/api/incidents/{iid}/ack", headers=API, json={"by": "alice"}).json()["status"] == "acknowledged"
    assert client.post(f"/api/incidents/{iid}/assign", headers=API, json={"assignee": "bob"}).json()["assignee"] == "bob"
    note = client.post(f"/api/incidents/{iid}/notes", headers=API, json={"message": "looking"}).json()
    assert any(e["kind"] == "note" for e in note["events"])
    assert client.post(f"/api/incidents/{iid}/resolve", headers=API).json()["status"] == "resolved"
    assert client.post(f"/api/incidents/{iid}/ack", headers=API).status_code == 409
    assert client.get("/api/incidents/99999", headers=API).status_code == 404
    assert client.post(f"/api/incidents/{iid}/run-playbook", headers=API).status_code == 202


def test_alertmanager(client):
    payload = {"alerts": [{
        "status": "firing", "fingerprint": "abc123",
        "labels": {"alertname": "HighMemory", "severity": "critical", "service": "worker"},
        "annotations": {"summary": "Memory > 95%"}}]}
    r = client.post("/webhooks/alertmanager", json=payload, headers=HOOK).json()
    assert r["results"][0]["action"] == "created" and r["results"][0]["severity"] == "sev1"
    payload["alerts"][0]["status"] = "resolved"
    assert client.post("/webhooks/alertmanager", json=payload, headers=HOOK).json()["results"][0]["action"] == "resolved"


def test_escalation_and_stats(client):
    iid = client.post("/webhooks/generic", headers=HOOK,
                      json={"title": "Unacked thing", "severity": "critical", "service": "x"}).json()["incident_id"]
    assert run_escalation_check() == 0  # too soon
    assert run_escalation_check(now=utcnow() + timedelta(minutes=6)) >= 1
    detail = client.get(f"/api/incidents/{iid}", headers=API).json()
    assert detail["escalation_level"] == 1
    assert any(e["kind"] == "escalation" for e in detail["events"])

    stats = client.get("/api/stats", headers=API).json()
    assert stats["total"] >= 1 and "open_by_severity" in stats
    assert len(client.get("/api/playbooks", headers=API).json()) >= 2
