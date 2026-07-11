from burbot_telemetry import (
    bind_correlation,
    current_correlation,
    extracted_trace_context,
    inject_trace_context,
)
from opentelemetry import trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags, TraceState


def test_w3c_context_propagates_without_payload_fields() -> None:
    span_context = SpanContext(
        trace_id=0x1234567890ABCDEF1234567890ABCDEF,
        span_id=0x1234567890ABCDEF,
        is_remote=False,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
        trace_state=TraceState(),
    )
    with trace.use_span(NonRecordingSpan(span_context)):
        carrier = inject_trace_context()

    assert set(carrier) <= {"traceparent", "tracestate"}
    with extracted_trace_context(carrier):
        extracted = trace.get_current_span().get_span_context()
        assert extracted.trace_id == span_context.trace_id


def test_correlation_bindings_restore_previous_context() -> None:
    assert current_correlation().job_id is None
    with bind_correlation(correlation_id="request-1", job_id="job-1"):
        assert current_correlation().job_id == "job-1"
    assert current_correlation().job_id is None
