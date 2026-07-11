# Retry storm

1. Confirm the affected queue, stage, error class, and dependency health without inspecting payloads.
2. Reduce queue-specific concurrency if PostgreSQL or a shared dependency is saturated.
3. Preserve workers and durable intents; do not bulk-publish messages manually.
4. Repair the dependency and watch retry rate, oldest intent age, and stage latency recover.
5. If needed, replay only terminal failed stages through `POST /v1/jobs/{job_id}/replay`.

