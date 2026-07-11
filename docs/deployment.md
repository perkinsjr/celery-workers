# Deployment

Local development uses `docker compose -f deploy/compose/compose.yaml up --build`. Compose starts
PostgreSQL and Redis, runs the advisory-locked Alembic migration, then starts API, queue-specific
workers, one scheduler, and the observability stack.

Render the portable Kubernetes base with:

```bash
kubectl kustomize deploy/kubernetes/base
```

Before applying it, replace the example image and create `burbot-secrets` with
`BURBOT_DATABASE_URL` and `BURBOT_BROKER_URL`. Kubernetes intentionally contains no PostgreSQL or
Redis workload: the platform owns their HA, backups, durability, and lifecycle. Run the migration
Job before rolling application Deployments; Alembic serializes concurrent runners with a
PostgreSQL advisory lock.

API, ingest, enrichment, and maintenance replicas scale independently. Keep scheduler replicas at
one. Scale from queue depth, oldest-message age, stage latency, CPU, and database saturation—not a
single global worker count. Worker termination grace is longer than the task limit; late ack,
leases, redelivery, and fencing remain the recovery boundary.

