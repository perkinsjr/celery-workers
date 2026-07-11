from kombu import Queue  # type: ignore[import-untyped]

INGEST_QUEUE = "ingest"
ENRICHMENT_QUEUE = "enrichment"
MAINTENANCE_QUEUE = "maintenance"

TASK_QUEUES = (
    Queue(INGEST_QUEUE, routing_key=INGEST_QUEUE),
    Queue(ENRICHMENT_QUEUE, routing_key=ENRICHMENT_QUEUE),
    Queue(MAINTENANCE_QUEUE, routing_key=MAINTENANCE_QUEUE),
)

TASK_ROUTES = {
    "burbot.ingest_document": {"queue": INGEST_QUEUE},
    "burbot.enrich_document": {"queue": ENRICHMENT_QUEUE},
    "burbot.deliver_intents": {"queue": MAINTENANCE_QUEUE},
    "burbot.reconcile_stages": {"queue": MAINTENANCE_QUEUE},
    "burbot.expire_jobs": {"queue": MAINTENANCE_QUEUE},
}
