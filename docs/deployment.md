# Deployment

Local development uses `docker compose -f deploy/compose/compose.yaml up --build`. Compose starts
PostgreSQL and Redis, runs the advisory-locked Alembic migration, then starts API, queue-specific
workers, one scheduler, and the observability stack.

Render the portable Kubernetes application base with:

```bash
kubectl kustomize deploy/kubernetes/base
```

Before deploying it, replace the example image and create `burbot-secrets` with
`BURBOT_DATABASE_URL` and `BURBOT_BROKER_URL`. Kubernetes intentionally contains no PostgreSQL or
Redis workload: the platform owns their HA, backups, durability, and lifecycle. Then run
`deploy/kubernetes/deploy.sh`. The script deletes and recreates the fixed-name migration Job, waits
for it to succeed, and only then rolls the application Deployments. Alembic also serializes
concurrent runners with a PostgreSQL advisory lock.

API, ingest, enrichment, and maintenance replicas scale independently. Keep scheduler replicas at
one; its `Recreate` rollout strategy prevents overlapping beat instances. Scale from queue depth,
oldest-message age, stage latency, CPU, and database saturation—not a
single global worker count. Worker termination grace is longer than the task limit; late ack,
leases, redelivery, and fencing remain the recovery boundary.
