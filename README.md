# Incident Response Automation

FastAPI service that ingests alerts, opens/deduplicates incidents, classifies severity, runs YAML
playbooks, escalates unacknowledged incidents and exposes a small dashboard.

## Structure
```
incident-response/
├── app/
│   ├── main.py              # FastAPI app, lifespan (DB init + escalation loop), /health, dashboard
│   ├── config.py            # env-driven settings
│   ├── database.py          # SQLAlchemy engine (Postgres on Railway, SQLite locally)
│   ├── models.py            # Incident, TimelineEvent
│   ├── schemas.py           # Pydantic models
│   ├── security.py          # API key + webhook token auth
│   ├── routers/
│   │   ├── webhooks.py      # POST /webhooks/generic, /webhooks/alertmanager
│   │   └── incidents.py     # REST API under /api
│   ├── services/
│   │   ├── classifier.py    # severity rules
│   │   ├── incidents.py     # dedupe, ack, resolve, stats
│   │   ├── playbooks.py     # YAML playbook engine
│   │   ├── notifier.py      # Slack / generic webhook
│   │   └── escalation.py    # background escalation loop
│   └── static/index.html    # dashboard
├── playbooks/default.yaml   # automation definitions
├── tests/test_api.py
├── Dockerfile  railway.json  requirements*.txt  .env.example
```

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # then edit API_KEY / WEBHOOK_TOKEN
export $(grep -v '^#' .env | xargs)
pytest -q
uvicorn app.main:app --reload   # http://localhost:8000
```

## Try it
```bash
curl -X POST "http://localhost:8000/webhooks/generic" \
  -H "X-Webhook-Token: $WEBHOOK_TOKEN" -H "Content-Type: application/json" \
  -d '{"title":"Checkout 5xx spike","service":"checkout","severity":"critical","source":"datadog"}'

curl -H "X-API-Key: $API_KEY" http://localhost:8000/api/incidents
```
Interactive API docs: `/docs`.

## Deploy to Railway
1. Push this folder to a GitHub repo.
2. Railway -> New Project -> Deploy from GitHub repo (it detects the Dockerfile / railway.json).
3. In the project: New -> Database -> Add PostgreSQL. Then in your service -> Variables -> New Variable
   -> `DATABASE_URL` = `${{Postgres.DATABASE_URL}}`.
4. Add variables: `API_KEY`, `WEBHOOK_TOKEN`, optionally `SLACK_WEBHOOK_URL`, `CRITICAL_SERVICES`.
5. Service -> Settings -> Networking -> Generate Domain. Check `https://<domain>/health`.
6. Point your monitors at `https://<domain>/webhooks/generic?token=<WEBHOOK_TOKEN>`
   (or `/webhooks/alertmanager`).

Keep a single replica: escalation runs inside the app process.
