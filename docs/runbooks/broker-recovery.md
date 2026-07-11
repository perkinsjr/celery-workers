# Broker recovery

1. Keep PostgreSQL available; it is the recovery authority. Pause submission if pending-intent age
   breaches the service objective.
2. Restore Redis and verify connectivity from API and maintenance workloads.
3. Run `burbot.deliver_intents` repeatedly in bounded pages. Duplicate publication is safe.
4. Watch pending-intent age, queue depth, duplicates, and database load until the backlog clears.
5. Do not mark intents delivered by hand or claim exactly-once recovery.

