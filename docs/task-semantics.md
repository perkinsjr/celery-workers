# Task semantics

Queues are `ingest`, `enrichment`, and `maintenance`. Tasks accept JSON only, acknowledge late,
reject on worker loss, prefetch one message, and use soft/hard time limits. Late acknowledgement is
safe because durable conditional transitions guard effects.

Transient failures persist the attempt and a uniquely keyed delayed dispatch intent with bounded
backoff. Permanent failures do not retry. Exhaustion produces one terminal failed execution.
Ingest success commits normalized content, an enrichment execution, and its intent atomically.
Enrichment success commits the deterministic result and updates aggregate job counters.

Failure injection is fake-data-only:

- `{"mode":"transient","transient_failures":2}` fails two attempts.
- `{"mode":"permanent"}` terminates immediately.
- `{"mode":"slow","delay_seconds":5}` exercises timing behavior.
- `{"mode":"worker_loss"}` is reserved for the process-kill harness.

The guarantee is at-least-once delivery plus idempotent durable effects. Celery task IDs aid
correlation but are not uniqueness guards.

## Retention and idempotency

The hourly retention task locks and removes only terminal jobs older than
`BURBOT_RETENTION_DAYS`, in batches of 100. It preserves the idempotency key, payload fingerprint,
and original job ID as a tombstone for `BURBOT_IDEMPOTENCY_TOMBSTONE_DAYS`. During that window an
equivalent submission returns HTTP 410 with the original job ID; conflicting content remains HTTP
409. After tombstone expiry the key may create a new job. Repeated cleanup is idempotent, and jobs
marked `expiring` cannot be replayed.
