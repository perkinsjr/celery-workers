# Schema migration

1. Use expand/contract changes. New code must tolerate the expanded schema while old pods run.
2. Back up and test restore procedures according to the platform's PostgreSQL policy.
3. Run `BURBOT_ROLE=migrate` or the `burbot-migrate` Job before application rollout.
4. The migration takes a PostgreSQL advisory lock; investigate rather than bypassing a lock wait.
5. Roll workloads, verify mixed-version reads/writes, then contract only after old versions are gone.

