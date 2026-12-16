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
        self.last_seen: datetime | None = None   # nodata rules


class Detector:
    def __init__(self, rules: list[Rule] | None = None):
        self._states: dict[str, list[_RuleState]] = {}
        for rule in (rules if rules is not None else default_rules()):
            self._states.setdefault(rule.sensor_id, []).append(_RuleState(rule))
        self._count = 0
        self._latest: dict[str, float] = {}      # newest value per sensor (for diff rules)
        self._meta: dict[str, Reading] = {}      # last full reading per sensor (describes silent ones)
        self._nodata = [st for sts in self._states.values() for st in sts if st.rule.kind == "nodata"]

    @property
    def alerts_raised(self) -> int:
        """How many alerts this detector has raised so far (the dashboard shows it per run)."""
        return self._count

    def update(self, ts: datetime, readings: list[Reading]) -> list[Alert]:
        alerts = []
        for r in readings:
            self._latest[r.sensor_id] = r.value
            self._meta[r.sensor_id] = r
        for r in readings:
            for st in self._states.get(r.sensor_id, []):
                alert = self._step(st, ts, r)
                if alert:
                    alerts.append(alert)
        alerts.extend(self._silent_sensors(ts, {r.sensor_id for r in readings}, readings))
        return alerts

    def _silent_sensors(self, ts: datetime, seen: set[str], readings: list[Reading]) -> list[Alert]:
        """nodata rules: alert when a sensor sends nothing for window_s."""
        out = []
        for st in self._nodata:
            rule = st.rule
            if st.last_seen is None or rule.sensor_id in seen:
                st.last_seen = ts
                st.active = False
                continue
            if rule.sensor_id not in self._meta:
                continue                      # never heard from it: nothing to describe
            if not st.active and (ts - st.last_seen).total_seconds() >= rule.window_s:
                st.active = True
                self._count += 1
                out.append(Alert(
                    alert_id=f"ALT-{self._count:04d}", raised_at=ts, started_at=st.last_seen,
                    system=self._meta[rule.sensor_id].system, sensor_id=rule.sensor_id,
                    location=self._meta[rule.sensor_id].location, metric=self._meta[rule.sensor_id].metric,
                    unit=self._meta[rule.sensor_id].unit, rule="nodata", value=0.0, limit=float(rule.window_s),
                    message=f"{self._meta[rule.sensor_id].location}: no data for {rule.window_s}s (sensor offline?)",
                    severity=rule.severity))
        return out

    # --- one rule, one reading ---
    def _step(self, st: _RuleState, ts: datetime, r: Reading) -> Alert | None:
        rule = st.rule
        if rule.kind == "nodata":
            return None
        st.history.append((ts, r.value))
        keep = rule.window_s + 1
        while (ts - st.history[0][0]).total_seconds() > keep:
            st.history.popleft()

        if self._condition(st, ts, r.value) and self._gate_open(rule):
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

    def _gate_open(self, rule: Rule) -> bool:
        """A gated rule only applies while another sensor satisfies 'ID>x' or 'ID<x'."""
        if not rule.gate:
            return True
        for op in (">", "<"):
            if op in rule.gate:
                sensor, threshold = rule.gate.split(op)
                other = self._latest.get(sensor)
                if other is None:
                    return False
                return other > float(threshold) if op == ">" else other < float(threshold)
        return True

    def _condition(self, st: _RuleState, ts: datetime, value: float) -> bool:
        rule = st.rule
        if rule.kind == "high":
            return value > rule.limit
        if rule.kind == "low":
            return value < rule.limit
        if rule.kind == "band":
            index = ts.weekday() * 24 + ts.hour if len(rule.bands) == 168 else ts.hour
            low, high = rule.bands[index]
            return value < low or value > high
        if rule.kind == "diff":
            other = self._latest.get(rule.other)
            return other is not None and abs(value - other) > rule.limit
        oldest_ts, oldest_value = st.history[0]
        covered = (ts - oldest_ts).total_seconds() >= rule.window_s
        if rule.kind == "rate":
            return covered and abs(value - oldest_value) > rule.limit
        if rule.kind == "rise":                      # an early warning: climbing faster than normal (overheating)
            return covered and value - oldest_value > rule.limit
        if rule.kind == "fall":                      # dropping faster than normal (a level draining)
            return covered and oldest_value - value > rule.limit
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
            "rise": f"{r.metric} is rising fast: up more than {rule.limit} {r.unit} within {rule.window_s}s (now {r.value})",
            "fall": f"{r.metric} is falling fast: down more than {rule.limit} {r.unit} within {rule.window_s}s (now {r.value})",
            "flatline": f"{r.metric} has not changed for {rule.window_s}s (sensor stuck?)",
            "band": f"{r.metric} {r.value} {r.unit} is outside its normal range for this time of day",
            "diff": f"{r.metric} {r.value} {r.unit} differs from its twin sensor {rule.other} by more than {rule.limit}",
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
