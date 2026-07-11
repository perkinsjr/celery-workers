.PHONY: sync lock format format-check lint typecheck test check

sync:
	uv sync --all-packages --locked

lock:
	uv lock

format:
	uv run ruff format .
	uv run ruff check --fix .

format-check:
	uv run ruff format --check .

lint:
	uv run ruff check .

typecheck:
	uv run mypy

test:
	uv run pytest

check: format-check lint typecheck test

