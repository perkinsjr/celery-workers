import ast
from pathlib import Path


def test_contracts_do_not_import_downstream_packages() -> None:
    source_root = Path(__file__).parents[1] / "src" / "burbot_contracts"
    forbidden = {
        "burbot_api",
        "burbot_persistence",
        "burbot_processing",
        "burbot_telemetry",
        "burbot_workers",
    }

    imported: set[str] = set()
    for source_file in source_root.glob("*.py"):
        tree = ast.parse(source_file.read_text(), filename=str(source_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.partition(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.partition(".")[0])

    assert imported.isdisjoint(forbidden)
