"""In-memory equity samples for one live copy session. No broker or disk I/O."""
from collections import deque
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class LiveReport:
    points: tuple[tuple[float, float], ...]  # timestamp and relative change only
    drawdown: float
    peak: float


class LiveSeries:
    def __init__(self):
        self._samples = deque(maxlen=20000)
        self._scope = None

    def reset(self):
        self._samples.clear()
        self._scope = None

    def append(self, scope, pnl):
        if pnl.get("mode") != "live" or not pnl.get("live_sample"):
            return
        ts, net = pnl["live_sample"]
        if not isfinite(ts) or ts <= 0 or not isfinite(net):
            return
        if self._scope != scope:
            self.reset()
            self._scope = scope
        if self._samples and self._samples[-1][0] >= ts:
            return
        self._samples.append((ts, net))

    def report(self, scope, days=0):
        if self._scope != scope or len(self._samples) < 2:
            return None
        cutoff = self._samples[-1][0] - days * 86400 if days else 0
        data = [(ts, net) for ts, net in self._samples if ts >= cutoff]
        if len(data) < 2 or data[0][1] <= 0:
            return None
        start = high = data[0][1]
        points = []
        drawdown = 0.0
        for ts, net in data:
            high = max(high, net)
            drawdown = max(drawdown, (high - net) / high)
            points.append((ts, net / start - 1))
        return LiveReport(tuple(points), drawdown, high / start - 1)
