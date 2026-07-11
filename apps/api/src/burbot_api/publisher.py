from typing import Protocol

from burbot_persistence import DispatchIntent


class IntentPublisher(Protocol):
    def publish(self, intent: DispatchIntent) -> None: ...

    def ping(self) -> bool: ...


class UnconfiguredPublisher:
    def publish(self, intent: DispatchIntent) -> None:
        del intent
        raise RuntimeError("broker publisher is not configured")

    def ping(self) -> bool:
        return False
