from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_readme_commands_reference_existing_assets() -> None:
    readme = (ROOT / "README.md").read_text()
    for path in (
        "deploy/compose/compose.yaml",
        "deploy/kubernetes/base",
        "packages/processing/tests",
        "workers/tests",
    ):
        assert path in readme
        assert (ROOT / path).exists()
    assert "make sync" in readme
    assert "make check" in readme


def test_documented_roles_and_queues_match_runtime() -> None:
    task_docs = (ROOT / "docs/task-semantics.md").read_text()
    entrypoint = (ROOT / "scripts/container-entrypoint.sh").read_text()
    compose = (ROOT / "deploy/compose/compose.yaml").read_text()
    for queue in ("ingest", "enrichment", "maintenance"):
        assert f"`{queue}`" in task_docs
        assert queue in entrypoint
    for service in ("api", "ingest-worker", "enrichment-worker", "maintenance-worker", "scheduler"):
        assert f"  {service}:" in compose


def test_required_operator_documents_exist() -> None:
    paths = (
        "docs/architecture.md",
        "docs/task-semantics.md",
        "docs/deployment.md",
        "docs/observability.md",
        "docs/runbooks/retry-storm.md",
        "docs/runbooks/stuck-work.md",
        "docs/runbooks/broker-recovery.md",
        "docs/runbooks/schema-migration.md",
    )
    assert all((ROOT / path).is_file() for path in paths)
