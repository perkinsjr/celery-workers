from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_container_is_multi_stage_non_root_and_exec_driven() -> None:
    dockerfile = (ROOT / "deploy/docker/Dockerfile").read_text()
    entrypoint = (ROOT / "scripts/container-entrypoint.sh").read_text()

    assert dockerfile.count("FROM ") >= 3
    assert "USER 10001:10001" in dockerfile
    for workspace in ("apps", "packages", "workers"):
        assert f"/app/{workspace} /app/{workspace}" in dockerfile
    assert 'ENTRYPOINT ["/usr/local/bin/burbot-entrypoint"]' in dockerfile
    assert 'CMD ["api"]' in dockerfile
    assert "ca-certificates" in dockerfile
    assert "${PORT:-8080}" in entrypoint
    for role in ("api", "ingest", "enrichment", "maintenance", "scheduler", "migrate"):
        assert role in entrypoint
    assert "exec " in entrypoint
    assert (
        '--schedule="${BURBOT_BEAT_SCHEDULE_PATH:-/var/run/burbot/celerybeat-schedule}"'
        in entrypoint
    )


def test_compose_defines_complete_local_topology() -> None:
    compose = (ROOT / "deploy/compose/compose.yaml").read_text()
    for service in (
        "postgres:",
        "redis:",
        "migrate:",
        "api:",
        "ingest-worker:",
        "enrichment-worker:",
        "maintenance-worker:",
        "scheduler:",
        "otel-collector:",
        "prometheus:",
        "grafana:",
    ):
        assert service in compose
    assert "service_completed_successfully" in compose
    assert "stop_grace_period: 6m" in compose
    assert "PORT: 8000" in compose


def test_kubernetes_base_has_independent_hardened_roles_and_external_dependencies() -> None:
    base = ROOT / "deploy/kubernetes/base"
    manifests = "\n".join(path.read_text() for path in base.rglob("*.yaml"))

    for component in ("api", "ingest", "enrichment", "maintenance", "scheduler", "migration"):
        assert f"app.kubernetes.io/component: {component}" in manifests
    assert "metadata: {name: burbot-scheduler}" in manifests
    scheduler = (base / "scheduler/deployment.yaml").read_text()
    assert "replicas: 1" in scheduler
    assert "strategy: {type: Recreate}" in scheduler
    assert "mountPath: /var/run/burbot" in scheduler
    assert "emptyDir: {}" in scheduler
    assert "readOnlyRootFilesystem: true" in manifests
    assert "runAsNonRoot: true" in manifests
    assert "resources:" in manifests
    for role in ("api", "ingest", "enrichment", "maintenance", "scheduler", "migration"):
        assert f"serviceAccountName: burbot-{role}" in manifests
        assert f"secretRef: {{name: burbot-{role}-secrets}}" in manifests
    assert manifests.count("automountServiceAccountToken: false") >= 12
    assert "kind: NetworkPolicy" in manifests
    assert "name: burbot-default-deny" in manifests
    assert "policyTypes: [Ingress, Egress]" in manifests
    assert "port: 5432" in manifests
    assert "port: 6379" in manifests
    assert "port: 4317" in manifests
    assert "secretRef: {name: burbot-secrets}" not in manifests
    assert "kind: StatefulSet" not in manifests
    assert "name: postgres" not in manifests
    assert "name: redis" not in manifests


def test_kubernetes_deploy_gates_rollout_on_a_fresh_migration_job() -> None:
    deploy_script = (ROOT / "deploy/kubernetes/deploy.sh").read_text()
    kustomization = (ROOT / "deploy/kubernetes/base/kustomization.yaml").read_text()

    delete = deploy_script.index("delete job burbot-migrate")
    migrate = deploy_script.index('apply -f "$base_dir/migrations/job.yaml"')
    wait = deploy_script.index("wait --for=condition=complete job/burbot-migrate")
    rollout = deploy_script.index('apply -k "$base_dir"')
    assert delete < migrate < wait < rollout
    assert "migrations/job.yaml" not in kustomization
    assert deploy_script.index("security/serviceaccounts.yaml") < migrate
    for role in ("api", "ingest", "enrichment", "maintenance", "scheduler", "migration"):
        assert f"burbot-{role}-secrets" in deploy_script


def test_alembic_uses_environment_database_url_without_embedded_credentials() -> None:
    env = (ROOT / "migrations/env.py").read_text()
    config = (ROOT / "alembic.ini").read_text()

    assert 'config.set_main_option("sqlalchemy.url"' in env
    assert "Settings().database_url" in env
    assert "postgresql+psycopg://" not in config
