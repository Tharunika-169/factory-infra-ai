"""The detector: watches readings moment by moment and raises Alerts.

    update(timestamp, [readings])  ->  [Alert, ...]   (usually empty)

Per (sensor, rule) it remembers:
  - history     recent values (needed by rate / flatline)
  - true_since  when the condition first became true (for persistence)
  - active      an alert was already raised, don't repeat it
  - false_since when the condition went away (to allow a future re-alert)
"""
from collections import deque
from datetime import datetime
from typing import Iterable

from detector.alert import Alert
from detector.rules import Rule, default_rules
from simulator.models import Reading
from simulator.player import replay


class _RuleState:
    def __init__(self, rule: Rule):
        self.rule = rule
        self.history: deque[tuple[datetime, float]] = deque()
        self.true_since: datetime | None = None
        self.false_since: datetime | None = None
        self.active = False


class Detector:
    def __init__(self, rules: list[Rule] | None = None):
        self._states: dict[str, list[_RuleState]] = {}
        for rule in (rules if rules is not None else default_rules()):
            self._states.setdefault(rule.sensor_id, []).append(_RuleState(rule))
        self._count = 0

    def update(self, ts: datetime, readings: list[Reading]) -> list[Alert]:
        alerts = []
        for r in readings:
            for st in self._states.get(r.sensor_id, []):
                alert = self._step(st, ts, r)
                if alert:
                    alerts.append(alert)
        return alerts

    # --- one rule, one reading ---
    def _step(self, st: _RuleState, ts: datetime, r: Reading) -> Alert | None:
        rule = st.rule
        st.history.append((ts, r.value))
        keep = rule.window_s + 1
        while (ts - st.history[0][0]).total_seconds() > keep:
            st.history.popleft()

        if self._condition(st, ts, r.value):
            st.false_since = None
            if st.true_since is None:
                st.true_since = ts
            persisted = (ts - st.true_since).total_seconds() >= rule.persist_s
            if persisted and not st.active:
                st.active = True
                return self._make_alert(st, ts, r)
        else:
            st.true_since = None
            if st.false_since is None:
                st.false_since = ts
            if st.active and (ts - st.false_since).total_seconds() >= rule.clear_s:
                st.active = False
        return None

    def _condition(self, st: _RuleState, ts: datetime, value: float) -> bool:
        rule = st.rule
        if rule.kind == "high":
            return value > rule.limit
        if rule.kind == "low":
            return value < rule.limit
        oldest_ts, oldest_value = st.history[0]
        covered = (ts - oldest_ts).total_seconds() >= rule.window_s
        if rule.kind == "rate":
            return covered and abs(value - oldest_value) > rule.limit
        if rule.kind == "flatline":
            return covered and len({v for _, v in st.history}) == 1
        raise ValueError(f"unknown rule kind: {rule.kind}")

    def _make_alert(self, st: _RuleState, ts: datetime, r: Reading) -> Alert:
        rule = st.rule
        self._count += 1
        what = {
            "high": f"{r.metric} {r.value} {r.unit} is above {rule.limit}",
            "low": f"{r.metric} {r.value} {r.unit} is below {rule.limit}",
            "rate": f"{r.metric} changed by more than {rule.limit} {r.unit} within {rule.window_s}s",
            "flatline": f"{r.metric} has not changed for {rule.window_s}s (sensor stuck?)",
        }[rule.kind]
        return Alert(
            alert_id=f"ALT-{self._count:04d}", raised_at=ts, started_at=st.true_since,
            system=r.system, sensor_id=r.sensor_id, location=r.location, metric=r.metric,
            unit=r.unit, rule=rule.kind, value=r.value, limit=rule.limit,
            message=f"{r.location}: {what}", severity=rule.severity)


def detect(readings: Iterable[Reading], rules: list[Rule] | None = None) -> list[Alert]:
    """Run a whole list of readings through a fresh Detector (handy for tests)."""
    detector = Detector(rules)
    alerts: list[Alert] = []
    for ts, group in replay(readings):
        alerts.extend(detector.update(ts, group))
    return alerts
