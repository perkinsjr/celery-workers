# Observability

API requests and tasks propagate W3C `traceparent`/`tracestate`. JSON logs bind correlation, job,
task, trace, and span identifiers where available. Payload content, document IDs, idempotency keys,
credentials, and raw exception data are redacted or excluded.

Domain metrics use bounded `stage` and `outcome` attributes for stage counts/duration and dispatch
gap. Never add job/document IDs or raw errors as labels. Local OTLP endpoints are 4317/4318;
Prometheus scrapes the collector on 8889 and Grafana uses Prometheus as its provisioned datasource.

Alert on sustained retry rate, oldest pending intent, expired leases, terminal failure rate, queue
age, and p95 stage latency. Telemetry exporter failure is nonfatal to processing and should be
alerted independently.

