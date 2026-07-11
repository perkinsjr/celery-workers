from collections.abc import Mapping
from typing import Literal

from opentelemetry import metrics
from opentelemetry.metrics import Counter, Histogram

Stage = Literal["ingest", "enrichment", "maintenance"]
Outcome = Literal["succeeded", "failed", "retry_scheduled", "duplicate", "fenced"]


class DomainMetrics:
    def __init__(self) -> None:
        meter = metrics.get_meter("burbot.domain")
        self.stage_outcomes: Counter = meter.create_counter("burbot.stage.outcomes")
        self.stage_duration: Histogram = meter.create_histogram("burbot.stage.duration", unit="s")
        self.dispatch_gap: Histogram = meter.create_histogram("burbot.dispatch.gap", unit="s")

    @staticmethod
    def attributes(*, stage: Stage, outcome: Outcome) -> Mapping[str, str]:
        return {"stage": stage, "outcome": outcome}

    def record_stage(self, *, stage: Stage, outcome: Outcome, duration: float) -> None:
        attributes = self.attributes(stage=stage, outcome=outcome)
        self.stage_outcomes.add(1, attributes)
        self.stage_duration.record(duration, attributes)
