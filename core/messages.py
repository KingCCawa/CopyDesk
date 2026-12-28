"""In-process trading messages. Session keys never carry configuration or credentials.

Frozen envelopes transfer ownership of their payload to one consumer. Producers
must not mutate a payload after publishing it, even when using a queued UI.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class SessionKey:
    generation: int  # monitoring start / stop
    revision: int    # each new binding, including confirmation with equal values


class RuntimeEvent:
    __slots__ = ()


@dataclass(frozen=True, slots=True)
class LeadBatch(RuntimeEvent):
    key: SessionKey
    fills: list = field(repr=False)
    meta: dict = field(repr=False)


@dataclass(frozen=True, slots=True)
class Snapshot(RuntimeEvent):
    key: SessionKey
    data: dict = field(repr=False)


@dataclass(frozen=True, slots=True)
class SyncFailure(RuntimeEvent):
    key: SessionKey
    message: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class AccountPositions(RuntimeEvent):
    key: SessionKey
    broker_epoch: int
    rows: list = field(repr=False)
    unrealized: float
    comparison: dict = field(repr=False)


@dataclass(frozen=True, slots=True)
class FetchDone(RuntimeEvent):
    job: int


@dataclass(frozen=True, slots=True)
class ExecutionDone(RuntimeEvent):
    job: int


@dataclass(frozen=True, slots=True)
class RefreshRequested(RuntimeEvent):
    """Refresh after a manual action. Never a command to place an order."""
