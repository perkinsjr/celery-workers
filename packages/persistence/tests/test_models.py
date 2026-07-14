from burbot_persistence import Base
from sqlalchemy import UniqueConstraint, inspect


def test_durable_tables_and_uniqueness_guards_are_declared() -> None:
    assert set(Base.metadata.tables) == {
        "jobs",
        "documents",
        "stage_executions",
        "stage_attempts",
        "dispatch_intents",
        "idempotency_tombstones",
    }

    jobs = Base.metadata.tables["jobs"]
    job_constraints = {
        tuple(column.name for column in constraint.columns)
        for constraint in jobs.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert ("owner_subject", "idempotency_key") in job_constraints

    execution_constraints = {
        tuple(column.name for column in constraint.columns)
        for constraint in Base.metadata.tables["stage_executions"].constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert ("document_id", "stage") in execution_constraints


def test_reconciliation_indexes_exist() -> None:
    execution_indexes = {
        index.name for index in inspect(Base.metadata.tables["stage_executions"]).indexes
    }
    intent_indexes = {
        index.name for index in inspect(Base.metadata.tables["dispatch_intents"]).indexes
    }

    assert "ix_execution_reconciliation" in execution_indexes
    assert "ix_dispatch_delivery" in intent_indexes
