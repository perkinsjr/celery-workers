import hashlib
import re
import time
from dataclasses import dataclass
from typing import Any


class TransientProcessingError(RuntimeError):
    pass


class PermanentProcessingError(ValueError):
    pass


@dataclass(frozen=True)
class NormalizedDocument:
    content: str


@dataclass(frozen=True)
class EnrichmentResult:
    category: str
    score: float
    entities: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"category": self.category, "score": self.score, "entities": list(self.entities)}


def apply_failure_directive(directive: dict[str, Any], *, attempt: int) -> None:
    mode = directive.get("mode", "none")
    if mode == "transient" and attempt <= int(directive.get("transient_failures", 0)):
        raise TransientProcessingError("injected transient failure")
    if mode == "permanent":
        raise PermanentProcessingError("injected permanent failure")
    if mode == "slow":
        time.sleep(float(directive.get("delay_seconds", 0)))
    if mode == "worker_loss":
        raise TransientProcessingError("worker-loss injection requires process harness")


def normalize(content: str, directive: dict[str, Any], *, attempt: int) -> NormalizedDocument:
    apply_failure_directive(directive, attempt=attempt)
    normalized = " ".join(content.split()).strip()
    if not normalized:
        raise PermanentProcessingError("document is empty after normalization")
    return NormalizedDocument(content=normalized)


def enrich(content: str, directive: dict[str, Any], *, attempt: int) -> EnrichmentResult:
    apply_failure_directive(directive, attempt=attempt)
    digest = hashlib.sha256(content.encode()).digest()
    categories = ("finance", "operations", "product")
    entities = tuple(sorted(set(re.findall(r"\b[A-Z][A-Za-z]{2,}\b", content))))[:5]
    return EnrichmentResult(
        category=categories[digest[0] % len(categories)],
        score=round(int.from_bytes(digest[1:3], "big") / 65535, 6),
        entities=entities,
    )
