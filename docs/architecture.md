# Architecture

The API validates a bounded synthetic batch and commits `jobs`, `documents`, initial
`stage_executions`, and `dispatch_intents` in one PostgreSQL transaction. Publication happens only
after commit. If Redis is unavailable, the job remains queryable and maintenance later republishes
the due intent.

Messages contain identifiers, a schema version, correlation fields, and W3C trace context—not
document content. Ingest and enrichment workers load canonical data from PostgreSQL and consume
separate queues. Maintenance owns intent delivery and expired-lease reconciliation; one Celery beat
scheduler emits periodic maintenance work.

Each claim conditionally changes a stage to `running`, increments its attempt and fencing token,
and grants a bounded lease. Completion requires the same token. A redelivered completed message is
a no-op; an expired claimant cannot overwrite its replacement. PostgreSQL is the product-facing
state authority and Redis is replaceable transport.

Dependency direction is contracts -> persistence/processing/telemetry -> API/workers. Sessions are
created per request or task and never cross concurrent execution boundaries.

