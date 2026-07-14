# Burbot: production Celery patterns

Burbot is a self-contained document-enrichment example built with FastAPI, Celery, PostgreSQL,
and Redis. Inputs and enrichments are synthetic, but the delivery model is production-oriented:
PostgreSQL owns state, transactional dispatch intents bridge database commits to the broker, and
workers use leases and fencing tokens to tolerate duplicate delivery.

## Run locally

Requirements: Docker with Compose v2.

```bash
docker compose -f deploy/compose/compose.yaml up --build
```

Submit a job:

```bash
curl -X POST http://localhost:8000/v1/jobs \
  -H 'content-type: application/json' \
  -H 'authorization: Bearer local-development-key' \
  -d '{"idempotency_key":"demo-key-123","documents":[{"external_id":"doc-1","content":"Acme builds useful Tools"}]}'
```

Poll `GET /v1/jobs/{job_id}`. Local Grafana and Prometheus are exposed on ports 3000 and 9090.
All `/v1/jobs` operations require the configured bearer key; health endpoints remain unauthenticated.

On Unkey Deploy, set `BURBOT_AUTH_MODE=unkey_sentinel`. Sentinel verifies the caller's Unkey API
key, permissions, and rate limits before forwarding the request. Burbot reads the verified
`X-Unkey-Principal` header and scopes jobs and idempotency keys to its `subject`.
Stop the stack with `docker compose -f deploy/compose/compose.yaml down -v`.

## Develop

Python 3.12 and `uv` 0.8.8 are supported.

```bash
make sync
make check
```

Useful focused commands include `uv run pytest packages/processing/tests workers/tests` and
`kubectl kustomize deploy/kubernetes/base`.

## Repository map

- `apps/api`: asynchronous submission, status, replay, and health API.
- `packages/contracts`: immutable configuration and versioned API/task schemas.
- `packages/persistence`: SQLAlchemy state model and fenced transition repository.
- `packages/processing`: deterministic fake processing and failure injection.
- `packages/telemetry`: W3C propagation, JSON logs, and domain metrics.
- `workers`: Celery topology, tasks, reconciliation, and scheduler.
- `deploy`: local Compose, image, observability, and portable Kustomize examples.

This demonstrates application-level production patterns. A real platform must still supply
PostgreSQL and Redis HA/backups, secret management, TLS/ingress, image signing/scanning, alert
routing, and capacity management. The system promises at-least-once delivery with idempotent
effects, not exactly-once messaging.

Terminal jobs are retained for 30 days by default. Idempotency tombstones remain for 90 days; an
equivalent request during that window returns HTTP 410 with the original job identity.

See [architecture](docs/architecture.md), [task semantics](docs/task-semantics.md),
[deployment](docs/deployment.md), and [observability](docs/observability.md).
