# Deployment

Local development uses `docker compose -f deploy/compose/compose.yaml up --build`. Compose starts
PostgreSQL and Redis, runs the advisory-locked Alembic migration, then starts API, queue-specific
workers, one scheduler, and the observability stack.

Render the portable Kubernetes application base with:

```bash
kubectl kustomize deploy/kubernetes/base
```

Before deploying it, replace the example image and create a separate Secret for each workload.
`burbot-api-secrets` contains `BURBOT_DATABASE_URL`, `BURBOT_BROKER_URL`, and a rotated,
high-entropy `BURBOT_API_KEY`. `burbot-ingest-secrets`, `burbot-enrichment-secrets`, and
`burbot-maintenance-secrets` contain database and broker credentials scoped to those roles.
`burbot-scheduler-secrets` uses a scheduler-scoped broker credential; if production settings
validation requires a database URL, use a login without schema or data privileges.
`burbot-migration-secrets` uses a short-lived, DDL-capable database credential and, when required
by settings validation, a broker credential without queue permissions. Do not reuse application
credentials for migrations.

Each workload has its own ServiceAccount and disables API token automount. The base applies a
default-deny policy and permits only DNS plus the external PostgreSQL, Redis, and OTLP ports needed
by each role. Kubernetes intentionally contains no PostgreSQL or Redis workload, so the portable
base selects ports rather than platform-specific destination labels or CIDRs. In an environment
overlay, restrict egress to the managed dependency CIDRs and API ingress to the ingress-controller
or gateway namespace. The platform owns dependency HA, backups, durability, TLS, credential
rotation, and lifecycle.

Then run `deploy/kubernetes/deploy.sh`. The script deletes and recreates the fixed-name migration
Job, waits for it to succeed, and only then rolls the application Deployments. Alembic also
serializes concurrent runners with a PostgreSQL advisory lock.

API, ingest, enrichment, and maintenance replicas scale independently. Keep scheduler replicas at
one; its `Recreate` rollout strategy prevents overlapping beat instances. Scale from queue depth,
oldest-message age, stage latency, CPU, and database saturation—not a
single global worker count. Worker termination grace is longer than the task limit; late ack,
leases, redelivery, and fencing remain the recovery boundary.

## Unkey Deploy

The image satisfies Unkey's container contract: it reads `PORT` with an `8080` fallback, has an
exec-form `CMD`, runs one foreground process, forwards `SIGTERM`, runs as a non-root user, and uses
`/tmp` for writable scheduler state. Deploy the same image as separate API, ingest, enrichment,
maintenance, and scheduler apps by assigning `BURBOT_ROLE` per app.

For the API app, set `BURBOT_AUTH_MODE=unkey_sentinel` and do not set `BURBOT_API_KEY`. Configure an
API-key authentication policy in Sentinel for `/v1/*`, then add rate-limit and permission policies.
Sentinel strips client-supplied `X-Unkey-Principal` values and forwards its verified Principal.
Burbot validates that Principal, requires `documents.submit`, `documents.read`, or
`documents.replay` for the corresponding route, and scopes jobs and idempotency keys to the
Principal `subject`.

Local Compose continues to use `BURBOT_AUTH_MODE=local_bearer` with
`BURBOT_API_KEY=local-development-key`; that mode is for development only.
