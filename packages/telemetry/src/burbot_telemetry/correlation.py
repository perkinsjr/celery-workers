from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass

from opentelemetry import context as otel_context
from opentelemetry import propagate, trace

_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)
_job_id: ContextVar[str | None] = ContextVar("job_id", default=None)
_task_id: ContextVar[str | None] = ContextVar("task_id", default=None)


@dataclass(frozen=True)
class Correlation:
    correlation_id: str | None
    job_id: str | None
    task_id: str | None
    trace_id: str | None
    span_id: str | None


def current_correlation() -> Correlation:
    span_context = trace.get_current_span().get_span_context()
    return Correlation(
        correlation_id=_correlation_id.get(),
        job_id=_job_id.get(),
        task_id=_task_id.get(),
        trace_id=f"{span_context.trace_id:032x}" if span_context.is_valid else None,
        span_id=f"{span_context.span_id:016x}" if span_context.is_valid else None,
    )


@contextmanager
def bind_correlation(
    *, correlation_id: str | None = None, job_id: str | None = None, task_id: str | None = None
) -> Iterator[None]:
    tokens: list[tuple[ContextVar[str | None], Token[str | None]]] = []
    for variable, value in (
        (_correlation_id, correlation_id),
        (_job_id, job_id),
        (_task_id, task_id),
    ):
        if value is not None:
            tokens.append((variable, variable.set(value)))
    try:
        yield
    finally:
        for variable, token in reversed(tokens):
            variable.reset(token)


def inject_trace_context() -> dict[str, str]:
    carrier: dict[str, str] = {}
    propagate.inject(carrier)
    return {key: value for key, value in carrier.items() if key in {"traceparent", "tracestate"}}


@contextmanager
def extracted_trace_context(carrier: Mapping[str, str]) -> Iterator[None]:
    safe_carrier = {
        key: value for key, value in carrier.items() if key in {"traceparent", "tracestate"}
    }
    token = otel_context.attach(propagate.extract(safe_carrier))
    try:
        yield
    finally:
        otel_context.detach(token)
