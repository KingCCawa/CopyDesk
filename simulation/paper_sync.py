"""Batch scheduling and receipt handling for public paper portfolios only."""
from dataclasses import dataclass

from simulation.trial import Trial

BATCH_SIZE = 3
FULL = "已达模拟跟单记录上限"
FAILED = "同步失败"


@dataclass(frozen=True)
class Batch:
    ids: tuple[str, ...]
    established: frozenset[str]
    next_cursor: int


def eligible(trials, verified):
    return trials if verified else trials[:BATCH_SIZE]


def plan(trials: list[Trial], verified: bool, cursor: int) -> Batch:
    active = eligible(trials, verified)
    if not active:
        return Batch((), frozenset(), 0)
    start = cursor if 0 <= cursor < len(active) else 0
    group = active[start:start+BATCH_SIZE]
    return Batch(tuple(t.pid for t in group), frozenset(t.pid for t in group if t.basis),
                 (start + len(group)) % len(active))


def apply_batch(trials, ids, data, marks, now, quotes, errors):
    """Update the requested portfolios only, preserving other batches' quotes."""
    for trial in trials:
        if trial.pid not in ids:
            continue
        pid = trial.pid
        try:
            trial.update(*data[pid], now)
            quotes[pid] = {f.symbol: marks[f.symbol] for f in trial.history.values()
                           if f.symbol in marks}
            errors.pop(pid, None)
        except OverflowError:
            errors[pid] = FULL
        except (KeyError, ValueError, TypeError, OSError):
            errors[pid] = FAILED
