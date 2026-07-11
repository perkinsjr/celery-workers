from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_container_is_multi_stage_non_root_and_exec_driven() -> None:
    dockerfile = (ROOT / "deploy/docker/Dockerfile").read_text()
    entrypoint = (ROOT / "scripts/container-entrypoint.sh").read_text()

    assert dockerfile.count("FROM ") >= 3
    assert "USER 10001:10001" in dockerfile
    assert 'ENTRYPOINT ["/usr/local/bin/burbot-entrypoint"]' in dockerfile
    for role in ("api", "ingest", "enrichment", "maintenance", "scheduler", "migrate"):
        assert role in entrypoint
    assert "exec " in entrypoint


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


def test_kubernetes_base_has_independent_hardened_roles_and_external_dependencies() -> None:
    base = ROOT / "deploy/kubernetes/base"
    manifests = "\n".join(path.read_text() for path in base.rglob("*.yaml"))

    for component in ("api", "ingest", "enrichment", "maintenance", "scheduler", "migration"):
        assert f"app.kubernetes.io/component: {component}" in manifests
    assert "metadata: {name: burbot-scheduler}" in manifests
    scheduler = (base / "scheduler/deployment.yaml").read_text()
    assert "replicas: 1" in scheduler
    assert "readOnlyRootFilesystem: true" in manifests
    assert "runAsNonRoot: true" in manifests
    assert "resources:" in manifests
    assert "secretRef: {name: burbot-secrets}" in manifests
    assert "kind: StatefulSet" not in manifests
    assert "name: postgres" not in manifests
    assert "name: redis" not in manifests

