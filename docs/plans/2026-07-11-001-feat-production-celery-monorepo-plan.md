---
title: Production Celery Processing Monorepo - Plan
type: feat
date: 2026-07-11
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: ce-plan-bootstrap
execution: code
deepened: 2026-07-11
---

# Production Celery Processing Monorepo - Plan

## Goal Capsule

- **Objective:** Create a runnable Python monorepo that demonstrates how an API safely submits synthetic document-processing work to specialized Celery workers and exposes durable job progress and results.
- **Authority:** This plan defines the application boundaries, processing lifecycle, reliability model, operational examples, and verification gates; implementation may refine non-contractual names and library patch versions.
- **Execution profile:** Build the shared foundation first, then persistence and dispatch, worker behavior, observability, deployment assets, and end-to-end proof.
- **Stop conditions:** Stop if an implementation choice requires real customer data, a paid external service, cloud-specific infrastructure, or replacing Celery, Redis, PostgreSQL, or FastAPI.
- **Tail ownership:** The final implementation unit owns the integrated smoke test, operational documentation, and confirmation that every earlier unit is represented in the production example.

---

## Product Contract

### Summary

Build a production-style, locally runnable monorepo around a synthetic document-enrichment pipeline. A FastAPI service accepts jobs, PostgreSQL remains the source of truth, Redis carries Celery messages, and independently scalable worker roles execute validated, idempotent stages with observable retries and failures.

### Problem Frame

Small Celery demonstrations usually hide the hard parts behind a single task and an in-memory result lookup. They do not show where durable job state belongs, how duplicate delivery is handled, how tasks are routed and retried, or how operators determine whether a worker is healthy.

This repository should be useful as a reference implementation: realistic enough to copy architectural patterns from, but self-contained enough to run without credentials or external data. Synthetic documents and deterministic fake enrichments make reliability paths testable without coupling the example to third-party availability.

### Actors

- A1. **API client** submits a batch, supplies an idempotency key, and polls durable status and results.
- A2. **API service** validates requests, atomically creates or reuses jobs with their first dispatch intents, attempts post-commit delivery, and serves health and job resources.
- A3. **Ingest worker** normalizes and validates synthetic documents.
- A4. **Enrichment worker** performs deterministic fake classification, entity extraction, and scoring.
- A5. **Maintenance subsystem** uses one beat scheduler to enqueue periodic work and maintenance workers to deliver pending intents, reconcile stale stages, and execute retention.
- A6. **Operator** observes queue health, task failures, traces, metrics, and structured logs and can safely replay eligible jobs.

### Requirements

**Submission and durable state**

- R1. The API accepts a bounded batch of synthetic documents and returns a durable job identifier without waiting for processing.
- R2. Repeating a submission with the same idempotency key and equivalent payload returns the original job; reusing the key with a different payload is rejected.
- R3. PostgreSQL stores the canonical job, document, stage-attempt, and terminal result state; Celery's result backend is not the product-facing source of truth.
- R4. The API exposes job-level progress, per-document outcomes, timestamps, retry metadata, and sanitized failure summaries.

**Worker processing and reliability**

- R5. Processing uses separate ingest, enrichment, and maintenance queues so worker roles can scale and fail independently.
- R6. Every task is safe under duplicate delivery and records a durable stage transition before producing the next task.
- R7. Transient failures retry with bounded exponential backoff and jitter; permanent validation failures terminate without retry; exhausted retries produce an inspectable failed state.
- R8. Worker shutdown does not silently convert in-flight work into success, and eligible interrupted tasks can be redelivered without duplicate results.
- R9. A scheduled maintenance task detects stale non-terminal jobs and reconciles them without racing active work.
- R10. A deterministic failure-injection mode can trigger transient, permanent, slow, and worker-loss scenarios using fake data only.

**Operations and delivery**

- R11. Local development runs through Docker Compose with API, dedicated worker roles, scheduler, PostgreSQL, Redis, and an OpenTelemetry-compatible local observability stack.
- R12. Every service emits structured logs with correlation identifiers and exposes or exports useful task, queue, latency, retry, and terminal-state telemetry.
- R13. Kubernetes examples run the API, worker roles, scheduler, migrations, and telemetry collector with resource bounds, probes, disruption-safe shutdown, and independently configurable replicas.
- R14. CI verifies formatting, static types, unit tests, integration tests against real Redis and PostgreSQL, container builds, and Kubernetes manifest rendering.
- R15. Documentation explains architecture, local operation, task semantics, failure drills, deployment assumptions, scaling signals, and recovery procedures.

### Key Flows

- F1. **Submit and process a batch**
  - **Trigger:** A1 submits valid synthetic documents and an idempotency key.
  - **Actors:** A1, A2, A3, A4
  - **Steps:** A2 atomically commits a queued job and ingest dispatch intent, attempts delivery after commit, workers claim stage transitions, enrichment completes each document, and an aggregate transition marks the job terminal.
  - **Outcome:** A1 can retrieve a complete result whose progress history remains in PostgreSQL.
  - **Covered by:** R1, R3, R4, R5, R6
- F2. **Repeat a submission safely**
  - **Trigger:** A1 retries after losing the original API response.
  - **Actors:** A1, A2
  - **Steps:** A2 compares the idempotency key and request fingerprint inside a transaction and returns the existing resource or rejects a conflicting reuse.
  - **Outcome:** Network retries create neither duplicate jobs nor ambiguous results.
  - **Covered by:** R2, R3
- F3. **Recover from a transient failure**
  - **Trigger:** Failure injection raises a retryable processing error.
  - **Actors:** A3 or A4, A6
  - **Steps:** The worker persists the failed attempt, retries with backoff, preserves correlation context, and either succeeds once or enters an exhausted terminal state.
  - **Outcome:** Operators can distinguish an active retry from a permanent failure and see the attempt history.
  - **Covered by:** R6, R7, R10, R12
- F4. **Reconcile interrupted work**
  - **Trigger:** A worker exits after claiming a task or A5 finds a stale stage lease.
  - **Actors:** A3 or A4, A5, A6
  - **Steps:** Duplicate-safe execution checks the persisted stage, a stale lease is reclaimed under a database lock, and processing resumes or is marked failed after policy limits.
  - **Outcome:** Work does not remain indefinitely active and replay does not duplicate results.
  - **Covered by:** R6, R8, R9
- F5. **Operate the example**
  - **Trigger:** A6 deploys, scales, or investigates the system.
  - **Actors:** A6
  - **Steps:** Health checks report dependency readiness, telemetry correlates API and task work, queues scale separately, and runbooks guide failure drills and recovery.
  - **Outcome:** The repository demonstrates an operable service rather than only application logic.
  - **Covered by:** R11, R12, R13, R14, R15

### Acceptance Examples

- AE1. **Lost submission response** — Given a committed job whose HTTP response was lost, when the same key and payload are resubmitted, then the API returns the same job identifier and only one processing chain exists.
- AE2. **Conflicting idempotency reuse** — Given an existing key, when it is reused with changed document content, then no new job is created and the conflict is observable to the caller.
- AE3. **Duplicate task delivery** — Given a completed enrichment stage, when the same task message is delivered again, then it performs no duplicate side effect and returns the existing stage outcome.
- AE4. **Transient recovery** — Given a document configured to fail twice transiently, when it is processed, then two attempts are recorded before one success and the job completes.
- AE5. **Permanent document failure** — Given an invalid synthetic document, when ingest runs, then that document fails without retry and the batch reaches the documented partial-failure terminal state.
- AE6. **Worker interruption** — Given a worker exits after claiming an unfinished stage, when redelivery or reconciliation occurs, then exactly one durable result is produced.
- AE7. **Dependency outage** — Given PostgreSQL or Redis is unavailable, when readiness is evaluated, then the affected component is removed from service while liveness does not create a restart storm.
- AE8. **Graceful termination** — Given a worker receives termination while processing, when its grace period expires normally, then it stops consuming new work and completes or safely releases the current task according to the acknowledgement policy.

### Scope Boundaries

**Included**

- One FastAPI application, shared Python packages, Celery task packages, dedicated worker process definitions, and a scheduler.
- Synthetic document generation and deterministic fake enrichment algorithms.
- Docker Compose for a complete local environment and portable Kubernetes manifests for production posture.
- Security hygiene for configuration and payload validation, but no end-user authentication system.

**Deferred to Follow-Up Work**

- Queue-depth autoscaling with KEDA; manifests and metrics should leave a clear integration point, while the base example uses configurable replicas and documents the signal.
- A dead-letter re-drive UI, workflow visualization UI, and administrative dashboard.
- Multi-region delivery, broker clustering, PostgreSQL high availability, and disaster-recovery automation.

**Outside this Product's Identity**

- Real document uploads, personal data, external AI APIs, or vendor credentials.
- Cloud-provider provisioning, Terraform, Helm chart publication, and a public ingress/TLS implementation.
- Exactly-once messaging claims; the system provides at-least-once delivery with idempotent effects.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Use a `uv` workspace with independently importable apps and shared packages.** One root lockfile keeps versions reproducible while package boundaries prevent the API and workers from becoming a single implicit module.
- KTD2. **Use Redis only as Celery broker and ephemeral coordination infrastructure.** PostgreSQL owns business state and attempt history, avoiding product behavior that depends on result-backend retention or Redis persistence policy.
- KTD3. **Create a transactional dispatch intent for every pipeline edge.** The transaction that creates a job, completes a stage, schedules a retry, or authorizes a replay also inserts one uniquely keyed dispatch intent. Publishers may deliver an intent more than once and mark it delivered afterward; reconciliation republishes unfinished intents and worker idempotency absorbs duplicates.
- KTD4. **Represent processing as explicit per-document stages, not a large opaque task.** Ingest and enrichment have durable leases and attempt records, making routing, retry, replay, partial failure, and progress observable.
- KTD5. **Use database uniqueness and conditional transitions as idempotency guards.** Celery task identifiers aid correlation but are not sufficient to prevent duplicate effects under redelivery or manual replay.
- KTD6. **Enable late acknowledgement only for idempotent worker tasks.** Durable retry state and delayed dispatch intents are authoritative for domain retries; Celery publishes those intents with countdown/ETA but does not independently create a competing retry. Worker-loss redelivery is paired with leases, bounded attempts, time limits, and duplicate-safe state transitions.
- KTD7. **Keep Celery tasks synchronous at the execution boundary.** Each task creates and closes its own SQLAlchemy session; sessions are never shared across processes, threads, or task invocations.
- KTD8. **Run separate deployments for API, ingest, enrichment, maintenance, and scheduler.** This preserves independent concurrency, resource profiles, rollout behavior, and queue scaling; only one scheduler replica is active in the base topology.
- KTD9. **Propagate a correlation envelope, not full payloads, through Celery.** Messages carry schema version, job/document identifiers, trace context, and attempt intent; workers load canonical content from PostgreSQL.
- KTD10. **Use OpenTelemetry for traces and metrics plus JSON application logs.** API-to-task propagation and stable low-cardinality attributes are required; Celery events and Flower may assist local debugging but are not the sole production telemetry path.
- KTD11. **Use Alembic for all schema changes and a discrete migration job in Kubernetes.** Application pods never race automatic migrations during startup.
- KTD12. **Use one process per API container in Kubernetes.** Replication belongs to the workload controller, matching FastAPI's container guidance and simplifying resource and probe behavior.

### High-Level Technical Design

```mermaid
flowchart TB
  Client[API client] --> API[FastAPI service]
  API --> DB[(PostgreSQL source of truth)]
  API --> Intent[Post-commit intent delivery]
  Intent --> Broker[(Redis broker)]
  Broker --> Ingest[Ingest workers]
  Broker --> Enrich[Enrichment workers]
  Broker --> Maintain[Maintenance workers]
  Beat[Celery beat scheduler] --> Broker
  Ingest --> DB
  Enrich --> DB
  Maintain --> DB
  Maintain --> Intent
  API --> OTel[OpenTelemetry collector]
  Ingest --> OTel
  Enrich --> OTel
  Maintain --> OTel
  OTel --> Observe[Local traces and metrics backends]
```

The API commits a job, its document rows, and the first dispatch intent in one transaction. After commit, the producing API or worker process attempts immediate delivery and marks the intent delivered; maintenance workers continuously repair abandoned or unfinished intents. A task claims a stage with a conditional PostgreSQL update, records an attempt and lease generation, performs deterministic processing, and commits the outcome plus any next-stage intent atomically. Duplicate messages become no-ops, and a stale worker cannot commit or dispatch after its fencing token has been superseded.

Job status is derived from document terminal states and cached on the job row in the same transaction as the transition that changes the aggregate. Atomic counter changes and a locked terminalization check must remain equivalent to canonical SQL recomputation under concurrent final-document completion.

### Data Model

- `jobs`: public identifier, idempotency key, payload fingerprint, aggregate status, document counts, timestamps, and terminal failure summary.
- `documents`: job ownership, synthetic input, normalized content, enrichment result, current stage/status, and optimistic version.
- `stage_executions`: one current projection per document and stage, with status, lease owner/expiry, monotonically increasing fencing token, next-attempt time, and optimistic version.
- `stage_attempts`: append-only attempt history beneath an execution, with a domain attempt number, Celery task identifier, timestamps, outcome class, and sanitized error metadata.
- `dispatch_intents`: uniquely keyed logical publications created atomically with their originating transition, including destination queue, envelope reference, availability time, delivery attempts, and dispatch timestamps.

Cardinality is bounded for enumerated statuses, stages, error classes, and metric labels. Raw content, exception stacks, idempotency keys, and document identifiers do not become metric attributes.

### Processing State Model

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: stage lease acquired
  running --> retry_scheduled: transient failure
  retry_scheduled --> running: retry or recovery claim
  running --> succeeded: durable output committed
  running --> failed: permanent or exhausted failure
  running --> queued: stale lease reconciled
  succeeded --> [*]
  failed --> [*]
```

Only explicitly enumerated conditional transitions are legal. A stage attempt is append-only after completion, while the document's current stage projection changes transactionally. Batch terminal policy is `completed`, `completed_with_errors`, or `failed` when no document produced a usable result.

### System-Wide Impact

- **API clients:** Receive asynchronous resources and must poll; request limits and idempotency semantics are part of the stable contract.
- **Developers:** Work from one lockfile and common commands while retaining package dependency direction and separately testable services.
- **Operators:** Scale worker queues independently, run exactly one scheduler, apply migrations before rollout, and use PostgreSQL as the recovery authority.
- **Data integrity:** Broker redelivery, API retries, scheduler duplication, and manual replay converge through the same database transition guards.
- **Performance:** Batch and content limits bound API and message size; prefetch, worker concurrency, soft/hard time limits, database pool sizing, and queue depth remain explicit configuration.
- **Security:** Images run as non-root, secrets enter through environment/secret references, serializers accept JSON only, and logged error/content fields are sanitized.

### Sequencing

1. Establish workspace contracts and configuration before any service imports them.
2. Land the schema and transition repository before API dispatch or Celery tasks.
3. Add API and workers against the same durable contract, with failure paths tested alongside happy paths.
4. Add telemetry before deployment assets so probes, dashboards, and runbooks use real signals.
5. Finish with real-service integration, container, and manifest verification rather than mocked-only confidence.

### Risks and Dependencies

- **Commit/publish gap:** Broker publication is not atomic with PostgreSQL. Mitigate with transactional dispatch intents, repeated publication, idempotent consumption, and crash-boundary tests before commit, after commit, after broker acceptance, and before delivery marking.
- **Duplicate delivery:** Late acknowledgements and worker loss can redeliver tasks. Mitigate with unique stage attempts, conditional claims, leases, and replay tests.
- **Retry storms:** A shared outage can cause synchronized retries. Mitigate with bounded exponential backoff, jitter, worker prefetch limits, queue-specific concurrency, and alerts on retry rate.
- **Stuck leases:** Crashed workers can leave work apparently active. Mitigate with database time, lease expiry, maintenance reconciliation, and an attempt ceiling.
- **Stale worker completion:** An expired worker can finish after replacement work starts. Mitigate with a monotonically increasing fencing token required by completion and downstream-intent transitions.
- **Scheduler duplication:** Multiple beat instances can emit duplicate maintenance tasks. Keep one replica and retain idempotency in maintenance tasks.
- **Broker loss:** Redis is not the business record. Reconciliation can republish unfinished durable work after recovery; production Redis durability and HA remain deployment-operator responsibilities.
- **Version drift:** Pin exact resolved dependency and image versions in lock/manifests, use automated update PRs, and verify upgrades through the full integration suite.
- **Rolling schema changes:** Old and new workloads overlap during deployment. Use expand/contract migrations, a single advisory-locked migration runner, mixed-version compatibility tests, and defer destructive contraction until old workloads are gone.
- **Timing mismatch:** Broker visibility, stage leases, task limits, and pod termination can create concurrent executions or interrupted commits. Define and test a single timing contract in which visibility and termination windows exceed valid execution plus commit overhead, while lease renewal and fencing bound recovery.

### External Guidance Applied

- Celery stable task guidance ties late acknowledgement to idempotent tasks and distinguishes application retry from worker-loss redelivery: `https://docs.celeryq.dev/en/stable/userguide/tasks.html`.
- Celery routing and monitoring guidance supports named queues, queue-specific workers, emitted task events, and inspectable lifecycle data: `https://docs.celeryq.dev/en/stable/userguide/routing.html` and `https://docs.celeryq.dev/en/stable/userguide/monitoring.html`.
- SQLAlchemy 2.0 documents sessions as mutable, stateful transaction contexts that must not be shared concurrently: `https://docs.sqlalchemy.org/en/20/orm/session_basics.html`.
- FastAPI recommends one process per container under Kubernetes and workload-level replication: `https://fastapi.tiangolo.com/deployment/server-workers/`.
- Kubernetes separates startup, readiness, and liveness semantics and supports independent stateless Deployments: `https://kubernetes.io/docs/concepts/workloads/pods/probes/` and `https://kubernetes.io/docs/concepts/workloads/controllers/`.
- OpenTelemetry Python supports application SDK initialization and library instrumentation for traces and metrics: `https://opentelemetry.io/docs/languages/python/instrumentation/`.

---

## Output Structure

```text
.
├── apps/
│   └── api/
│       ├── pyproject.toml
│       ├── src/burbot_api/
│       └── tests/
├── packages/
│   ├── contracts/
│   │   ├── pyproject.toml
│   │   ├── src/burbot_contracts/
│   │   └── tests/
│   ├── persistence/
│   │   ├── pyproject.toml
│   │   ├── src/burbot_persistence/
│   │   └── tests/
│   ├── processing/
│   │   ├── pyproject.toml
│   │   ├── src/burbot_processing/
│   │   └── tests/
│   └── telemetry/
│       ├── pyproject.toml
│       ├── src/burbot_telemetry/
│       └── tests/
├── workers/
│   ├── pyproject.toml
│   ├── src/burbot_workers/
│   └── tests/
├── migrations/
├── deploy/
│   ├── docker/
│   ├── compose/
│   ├── kubernetes/base/
│   └── observability/
├── tests/e2e/
├── docs/runbooks/
├── .github/workflows/
├── pyproject.toml
├── uv.lock
├── Makefile
└── README.md
```

---

## Implementation Units

### U1. Monorepo foundation and shared contracts

- **Goal:** Establish the reproducible workspace, dependency direction, configuration model, shared request/task schemas, and developer commands.
- **Requirements:** R1, R5, R10, R14
- **Dependencies:** None
- **Files:** `pyproject.toml`, `uv.lock`, `.python-version`, `.env.example`, `Makefile`, `apps/api/pyproject.toml`, `packages/contracts/pyproject.toml`, `packages/contracts/src/burbot_contracts/`, `packages/contracts/tests/`, `packages/persistence/pyproject.toml`, `packages/processing/pyproject.toml`, `packages/telemetry/pyproject.toml`, `workers/pyproject.toml`, `.github/dependabot.yml`
- **Approach:** Define a supported Python version, root `uv` workspace members, dependency groups, Ruff, mypy, pytest, and immutable Pydantic settings. Shared contracts own enums, bounded API models, task-envelope versioning, failure-injection directives, and correlation fields; they do not import service or persistence code.
- **Test Scenarios:**
  1. Workspace sync installs all members from the lockfile without undeclared imports.
  2. Valid and boundary-sized submission models serialize predictably.
  3. Oversized batches, unsupported task schema versions, and invalid failure directives are rejected.
  4. Production configuration fails fast when required database, broker, or telemetry values are absent.
- **Verification:** Workspace dependency checks, contract unit tests, formatting, lint, and static typing pass from root commands.

### U2. Durable schema, migrations, and transition repository

- **Goal:** Make PostgreSQL the transactional authority for job idempotency, stage claims, leases, attempts, results, and reconciliation candidates.
- **Requirements:** R2, R3, R4, R6, R9
- **Dependencies:** U1
- **Files:** `packages/persistence/src/burbot_persistence/`, `packages/persistence/tests/`, `migrations/env.py`, `migrations/versions/`, `alembic.ini`, `tests/integration/test_job_repository.py`, `tests/integration/test_stage_transitions.py`
- **Approach:** Use SQLAlchemy 2.x models and explicit session factories. Enforce idempotency, one execution per document-stage, monotonically numbered attempts, and unique dispatch intents in PostgreSQL. Use conditional updates or row locks for legal transitions, database timestamps for leases, and fencing tokens for completion. Migrations follow expand/contract compatibility and serialize runners with a PostgreSQL advisory lock.
- **Test Scenarios:**
  1. Concurrent creates with the same key and fingerprint yield one job.
  2. Reusing a key with another fingerprint produces a domain conflict without another row.
  3. Two workers racing to claim the same stage produce one lease owner.
  4. A completed stage cannot transition back to running or create a second durable result.
  5. An expired lease is reclaimable while a live lease is not.
  6. A stale claimant cannot commit or create a dispatch intent after a newer lease generation completes.
  7. Concurrent final-document transitions leave cached counters and terminal status equal to canonical recomputation.
  8. Old and new application versions can read and write during the expanded-schema rollout, and concurrent migration runners serialize safely.
- **Verification:** Repository unit tests and PostgreSQL-backed concurrency/migration integration tests pass.

### U3. Asynchronous submission and status API

- **Goal:** Provide the public create, retrieve, replay, and health surface while keeping request handling independent from worker execution.
- **Requirements:** R1, R2, R3, R4, R10
- **Dependencies:** U1, U2
- **Files:** `apps/api/src/burbot_api/main.py`, `apps/api/src/burbot_api/routes/`, `apps/api/src/burbot_api/dependencies.py`, `apps/api/src/burbot_api/services/`, `apps/api/tests/`, `tests/integration/test_api_dispatch.py`
- **Approach:** Keep routers thin and place submission/replay orchestration in services. Commit jobs and their first dispatch intent atomically, let a publisher deliver eligible intents, expose paginated bounded results, and separate live process health from dependency readiness. Replay is limited to failed or stale work and creates a new uniquely keyed intent through the same transition guards as automatic recovery.
- **Test Scenarios:**
  1. A valid submission creates one logical ingest intent containing identifiers rather than document content; repeated delivery still creates one durable stage effect.
  2. AE1 and AE2 idempotency behaviors hold under sequential and concurrent requests.
  3. Broker publish failure leaves a committed job discoverable by reconciliation and returns a documented service error.
  4. Polling shows monotonic progress and sanitized failure metadata across queued, active, retrying, and terminal jobs.
  5. Replay rejects active and successful stages but accepts an eligible failed stage without duplicating prior results.
  6. Liveness remains process-local; readiness fails independently for unavailable PostgreSQL or Redis.
- **Verification:** FastAPI unit tests and Redis/PostgreSQL integration tests prove the API-to-broker boundary and health semantics.

### U4. Celery topology and idempotent processing pipeline

- **Goal:** Implement dedicated queues and worker tasks for normalization, fake enrichment, aggregation, retries, and safe dispatch chaining.
- **Requirements:** R5, R6, R7, R8, R10
- **Dependencies:** U1, U2
- **Files:** `workers/src/burbot_workers/app.py`, `workers/src/burbot_workers/tasks/`, `workers/src/burbot_workers/signals.py`, `workers/src/burbot_workers/routing.py`, `packages/processing/src/burbot_processing/`, `packages/processing/tests/`, `workers/tests/`, `tests/integration/test_worker_pipeline.py`
- **Approach:** Register explicit task names and routes for ingest, enrichment, and maintenance. Configure JSON-only serialization, late acknowledgement on duplicate-safe tasks, worker-loss rejection, fair prefetch, soft/hard time limits, bounded jittered retries, and child recycling limits. Task functions remain thin: acquire a fenced durable claim, call deterministic processing, and commit the attempt, execution projection, retry state, aggregate change, and next dispatch intent within their declared transaction boundaries.
- **Execution note:** Prove each stage's duplicate and failure behavior before enabling late acknowledgement for that task.
- **Test Scenarios:**
  1. Valid synthetic documents traverse ingest and enrichment and produce deterministic results.
  2. AE3 duplicate deliveries return the persisted outcome without rerunning the effect.
  3. AE4 transient failures record attempts and eventually succeed within policy.
  4. AE5 permanent failures do not retry and yield the correct batch terminal state.
  5. Retry exhaustion records a terminal failure once and exposes its error class without sensitive details.
  6. Messages route only to their declared queue and an ingest-only worker does not consume enrichment work.
  7. Slow-task injection respects soft cleanup and hard termination policy.
  8. AE6 worker loss followed by redelivery produces one durable result.
  9. Suppressed publication after ingest completion or retry scheduling is recovered from its durable intent without another stage effect.
  10. Celery accepts only JSON task/result content and rejects unsupported serializers and envelope schema versions.
- **Verification:** Processing unit tests, Celery configuration tests, and real-broker worker integration tests pass without eager mode for delivery-sensitive scenarios.

### U5. Scheduled reconciliation and retention

- **Goal:** Recover commit-before-publish gaps and stale leases while cleaning expired synthetic records through idempotent scheduled work.
- **Requirements:** R8, R9, R10
- **Dependencies:** U2, U4
- **Files:** `workers/src/burbot_workers/schedules.py`, `workers/src/burbot_workers/tasks/maintenance.py`, `workers/tests/test_maintenance.py`, `tests/integration/test_reconciliation.py`
- **Approach:** Configure Celery beat with one scheduler role. Recovery scans bounded pages, republishes eligible dispatch intents, and reclaims expired leases within attempt limits. Retention uses a separate task, schedule, lock scope, and concurrency policy; it conditionally marks terminal jobs as expiring, blocks replay, deletes in bounded transactions, and preserves idempotency tombstones for a documented window.
- **Test Scenarios:**
  1. A committed intent is eventually delivered when reconciliation runs repeatedly, while duplicate publication produces one durable effect.
  2. A stale lease is reclaimed and completed without duplicate results.
  3. A live lease remains untouched.
  4. Work beyond the recovery attempt ceiling becomes failed and observable.
  5. Concurrent reconciliation executions partition or harmlessly skip locked candidates.
  6. Retention removes only terminal rows older than policy and preserves referential integrity.
  7. Retention racing replay or reconciliation has one winner, never deletes active work, and preserves documented same-key behavior through tombstone expiry.
- **Verification:** Scheduler configuration tests and PostgreSQL/Redis reconciliation integration tests pass.

### U6. Cross-process observability and operational health

- **Goal:** Correlate API requests, Celery tasks, database stages, and retries through stable logs, traces, metrics, and actionable health signals.
- **Requirements:** R4, R12
- **Dependencies:** U1, U3, U4, U5
- **Files:** `packages/telemetry/src/burbot_telemetry/`, `packages/telemetry/tests/`, `apps/api/src/burbot_api/telemetry.py`, `workers/src/burbot_workers/telemetry.py`, `deploy/observability/otel-collector.yaml`, `deploy/observability/prometheus.yml`, `deploy/observability/grafana/`, `tests/integration/test_trace_propagation.py`
- **Approach:** Initialize the OpenTelemetry SDK at each process entry point, instrument FastAPI, Celery, Redis, and SQLAlchemy where stable integrations exist, and add domain spans and low-cardinality metrics for stage duration, outcomes, retries, stale leases, dispatch gaps, and queue backlog. Propagate W3C trace context in the task envelope and bind correlation identifiers into JSON logs.
- **Test Scenarios:**
  1. A submission and its worker stages share one trace lineage across the broker boundary.
  2. Structured logs include job, task, stage, attempt, and trace identifiers where applicable.
  3. Metrics distinguish outcomes and queues without document IDs, raw errors, payloads, or idempotency keys as labels.
  4. Telemetry exporter failure does not fail document processing.
  5. Readiness reports dependencies while liveness remains safe during a transient downstream outage.
- **Verification:** Telemetry unit tests, trace-propagation integration tests, and local collector smoke checks show expected spans, metrics, and log fields.

### U7. Containerized local and Kubernetes production examples

- **Goal:** Package all process roles securely and provide reproducible local operation plus portable deployment manifests.
- **Requirements:** R11, R13
- **Dependencies:** U3, U4, U5, U6
- **Files:** `deploy/docker/Dockerfile`, `.dockerignore`, `deploy/compose/compose.yaml`, `deploy/kubernetes/base/kustomization.yaml`, `deploy/kubernetes/base/api/`, `deploy/kubernetes/base/workers/`, `deploy/kubernetes/base/scheduler/`, `deploy/kubernetes/base/migrations/`, `deploy/kubernetes/base/config/`, `deploy/kubernetes/base/observability/`, `scripts/container-entrypoint.sh`, `tests/smoke/test_compose_stack.py`
- **Approach:** Build one non-root multi-stage image with role-specific commands and an exec-form entrypoint. Compose owns health-gated PostgreSQL and Redis for local use. Kubernetes consumes externally managed PostgreSQL and Redis endpoints through Secret/config references and delegates their HA, backup, and lifecycle to the platform. Kustomize base manifests define one process per pod, queue-specific Deployments, one scheduler replica, an advisory-locked migration Job, Services, probes, resource requests/limits, security contexts, topology/disruption hints, and graceful termination aligned with the broker visibility, task-limit, lease, and fencing contract.
- **Test Scenarios:**
  1. A fresh Compose startup applies migrations and reaches ready state without manual ordering.
  2. The Compose smoke path submits a mixed batch, observes retry and partial-failure cases, and retrieves terminal results.
  3. SIGTERM causes API and each worker role to stop gracefully within configured termination periods.
  4. Containers run as non-root with a read-only root filesystem except declared writable paths.
  5. Rendered Kubernetes resources have unique names, valid selectors, probes, resource bounds, and only one scheduler replica.
  6. API and each queue worker can scale independently without changing shared configuration.
- **Verification:** Container image build, Compose smoke test, vulnerability scan, Kustomize render, and Kubernetes schema validation pass.

### U8. CI, end-to-end proof, and operator documentation

- **Goal:** Make the repository continuously verifiable and teach developers and operators how to run, extend, deploy, and recover the system.
- **Requirements:** R14, R15 and all acceptance examples
- **Dependencies:** U1 through U7
- **Files:** `.github/workflows/ci.yml`, `.github/workflows/container.yml`, `tests/e2e/test_processing_lifecycle.py`, `tests/e2e/test_failure_drills.py`, `README.md`, `docs/architecture.md`, `docs/task-semantics.md`, `docs/deployment.md`, `docs/observability.md`, `docs/runbooks/retry-storm.md`, `docs/runbooks/stuck-work.md`, `docs/runbooks/broker-recovery.md`, `docs/runbooks/schema-migration.md`, `LICENSE`
- **Approach:** Split fast static/unit checks from service-backed integration and end-to-end jobs, cache only safe dependency artifacts, and publish no credentials. Document delivery semantics honestly, include curl-based examples and deterministic failure drills, describe scaling by queue depth and stage latency, and state which production concerns the example delegates to platform operators.
- **Test Scenarios:**
  1. CI from a clean checkout runs every root verification command with pinned service versions.
  2. End-to-end tests cover AE1 through AE8 using real Redis, PostgreSQL, API, and worker processes.
  3. Killing a worker during the documented drill leaves no duplicate result or permanently stuck job.
  4. Suppressing initial dispatch demonstrates reconciliation repair.
  5. Documentation commands match Compose service names, ports, endpoints, and environment variables.
  6. A dependency or container build failure prevents manifest and end-to-end jobs from reporting success.
- **Verification:** The full CI-equivalent suite passes locally, documentation examples are exercised by smoke automation, and a clean Compose teardown leaves no undeclared host state.

---

## Verification Contract

| Gate | Applies to | Verification | Done signal |
|---|---|---|---|
| Workspace quality | U1-U8 | Root format check, Ruff, mypy, and package import-boundary checks | No violations or undeclared cross-package imports |
| Unit behavior | U1-U6 | Root pytest unit suite | Contracts, transitions, processors, tasks, and telemetry helpers pass deterministically |
| Persistence integration | U2, U3, U5 | Pytest against disposable PostgreSQL | Concurrency, idempotency, leases, aggregation, and migrations pass |
| Broker integration | U3-U6 | Pytest with real Redis and spawned Celery workers | Routing, retry, redelivery, reconciliation, and trace propagation pass without eager mode |
| API contract | U3 | OpenAPI snapshot plus API integration suite | Async resources, errors, pagination, and health semantics match the contract |
| Container smoke | U7, U8 | Build image and run the Compose lifecycle test | Fresh stack becomes ready and processes all deterministic scenarios |
| Deployment validation | U7 | Kustomize render plus Kubernetes schema/policy validation | All resources render and satisfy probe, resource, identity, and security expectations |
| Supply-chain check | U1, U7, U8 | Dependency audit, secret scan, and image vulnerability scan | No committed secret and no unaccepted high-severity finding |
| End-to-end reliability | U8 | Full synthetic failure-drill suite | AE1-AE8 pass against real service processes |

Tests that depend on delivery, worker loss, scheduling, or Redis must not use Celery eager mode. Unit tests may mock publication at a service seam, but at least one integration scenario must exercise every declared queue through a real worker process.

---

## Definition of Done

- The monorepo installs reproducibly from one lockfile and exposes documented root developer commands.
- A clean Docker Compose environment can submit, process, inspect, retry, reconcile, and expire synthetic jobs.
- PostgreSQL is the only product-facing state authority, and replay or duplicate delivery cannot create duplicate durable results.
- Ingest, enrichment, and maintenance workers consume only their intended queues and can be configured independently.
- Transient, permanent, slow, duplicate, publish-gap, and worker-loss paths are deterministic and covered by real-service tests.
- API and worker telemetry correlate one job across process boundaries without leaking payload data into logs or metric labels.
- Kubernetes resources render successfully and include migrations, probes, non-root security, resource bounds, graceful shutdown, and one scheduler replica.
- CI runs static, unit, integration, container, deployment, security, and end-to-end gates from a clean checkout.
- Architecture, task semantics, deployment, observability, scaling, and recovery documentation matches the implemented commands and configuration.
- The README clearly distinguishes demonstrated production patterns from platform concerns intentionally left to real deployments.
