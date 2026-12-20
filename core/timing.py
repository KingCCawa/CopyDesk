"""Measure observation latency without treating a REST order time as a fill time."""
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import datetime
from math import ceil
from statistics import median


@dataclass(frozen=True)
class Observation:
    seen_at: float
    order_age: float | None
    update_age: float | None
    baseline: bool


def _elapsed(now, timestamp):
    if timestamp is None:
        return None
    seconds = now - timestamp / 1000
    return round(seconds, 3) if seconds >= 0 else None


class SignalClock:
    """Track the first response containing each aggregated event, per monitoring session."""
    def __init__(self):
        self.observations = OrderedDict()
        self.samples = deque(maxlen=100)
        self.started = False

    def observe(self, fills, wall):
        new = []
        for f in fills:
            if f.key in self.observations:
                self.observations.move_to_end(f.key)
                continue
            age = _elapsed(wall, f.order_ms)
            update = _elapsed(wall, f.updated_ms)
            point = Observation(wall, age, update, not self.started)
            self.observations[f.key] = point
            if self.started:
                new.append(point)
                if age is not None:
                    self.samples.append(age)
        self.started = True
        while len(self.observations) > 4096:
            self.observations.popitem(last=False)
        ordered = sorted(self.samples)
        return dict(
            points={f.key: self.observations[f.key] for f in fills if f.key in self.observations},
            new=new, count=len(ordered), median=median(ordered) if ordered else None,
            p95=ordered[ceil(len(ordered)*.95)-1] if ordered else None,
        )


def describe_observation(obs):
    if not obs:
        return "—", ""
    if obs.baseline:
        return "基线", "首次同步已存在的历史记录，不计入延迟统计。"
    def fmt(age):
        return "未知" if age is None else f"{age:.1f} 秒"
    seen = datetime.fromtimestamp(obs.seen_at).strftime("%H:%M:%S")
    return fmt(obs.order_age), (f"本机首次看到 {seen}\n距订单创建 {fmt(obs.order_age)}"
                                f"\n距订单更新时间 {fmt(obs.update_age)}\n"
                                "创建和更新时间均不代表精确成交时间。")


def next_poll_wait(interval, elapsed, failures):
    """Keep steady start times. Never run a catch-up burst after a slow request."""
    if failures:
        return min(max(90, interval), interval * 2 ** min(failures - 1, 5))
    return max(1.0, interval - elapsed) if elapsed < interval else interval
