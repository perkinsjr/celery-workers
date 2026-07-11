# Stuck work

1. Compare the stage lease expiry with database time and confirm the owning worker is absent.
2. Verify the maintenance worker and single scheduler are healthy.
3. Run or enqueue `burbot.reconcile_stages`; it skips live leases and requeues expired leases.
4. Confirm a newer fencing token owns completion and the stale worker cannot commit.
5. Investigate repeated attempt exhaustion before replaying failed work.

