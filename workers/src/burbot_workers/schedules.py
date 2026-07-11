BEAT_SCHEDULE = {
    "deliver-pending-intents": {
        "task": "burbot.deliver_intents",
        "schedule": 5.0,
    },
    "reconcile-stale-stages": {
        "task": "burbot.reconcile_stages",
        "schedule": 30.0,
    },
    "expire-terminal-jobs": {
        "task": "burbot.expire_jobs",
        "schedule": 3600.0,
    },
}
