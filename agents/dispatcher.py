"""The Dispatcher: decides WHEN alerts are handed to an agent (the live part).

    CRITICAL alert  -> agent immediately
    other alerts    -> wait `wait_s`, collect everything that arrives, then run the agent once

One problem = one open incident per (system, asset), e.g. (water, Line 3). Alerts that keep
arriving (each within `gap_s` of the last) join the same incident. If new alerts join an
incident that was already reported, the agent runs again and sends an UPDATE with the same
incident id.

Power events can spread. While a power incident is younger than the correlation window,
non-critical hand-overs are held back; when the window closes, if three or more systems
alarmed around the power event they are merged into ONE cross-system incident.

With a PriorityRunner the agents work in parallel (critical first) and feed() returns at
once; `Dispatch.report` waits for the result. With a ReportStore every finished report is
saved. Call feed() with each moment's alerts, tick() every moment, flush() at the end.
"""
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import datetime

from agents.correlation import XSY_WINDOW_S, correlate, link_patterns
from agents.notify import report_message
from agents.incident import DEFAULT_GAP_S, Incident, asset_of, routing_system
from agents.report import Report
from detector.alert import Alert

DEFAULT_WAIT_S = 180   # collection window for non-critical alerts (example, to tune)


@dataclass(frozen=True)
class Dispatch:
    """One hand-over to an agent. With a runner the agent works in the background:
    `.report` waits for it if needed, `.done` says whether it has finished."""
    at: datetime
    reason: str        # critical | initial | update | cross-system
    future: Future

    @property
    def report(self) -> Report:
        return self.future.result()

    @property
    def done(self) -> bool:
        return self.future.done()


@dataclass
class _Open:
    system: str
    asset: str
    first_at: datetime
    alerts: list[Alert] = field(default_factory=list)
    last_alert_at: datetime | None = None
    pending_since: datetime | None = None   # oldest alert not yet sent to an agent
    reported: bool = False
    absorbed: bool = False                  # merged into a cross-system incident
    xsy_checked: bool = False

    @property
    def incident_id(self) -> str:
        slug = "".join(c for c in self.asset.lower() if c.isalnum())
        return f"INC-{self.system}-{slug}-{self.first_at:%Y%m%d-%H%M%S}"

    def snapshot(self) -> Incident:
        return Incident(self.incident_id, self.system, tuple(self.alerts), self.asset)


class Dispatcher:
    def __init__(self, router, wait_s: int = DEFAULT_WAIT_S, gap_s: int = DEFAULT_GAP_S,
                 runner=None, store=None, notifier=None):
        """runner: a PriorityRunner to run agents in parallel (critical first).
        store: a ReportStore that saves every finished report.
        notifier: told about critical and cross-system reports (a failing notifier never breaks reporting)."""
        self.router, self.wait_s, self.gap_s = router, wait_s, gap_s
        self.runner, self.store, self.notifier = runner, store, notifier
        self._open: dict[tuple[str, str], _Open] = {}

    # ---------- alerts in ----------
    def feed(self, ts: datetime, alerts: list[Alert]) -> list[Dispatch]:
        out, urgent = [], []
        for a in alerts:
            key = (routing_system(a), asset_of(a))
            inc = self._open.get(key)
            if inc is None or (ts - inc.last_alert_at).total_seconds() > self.gap_s:
                inc = self._open[key] = _Open(key[0], key[1], ts)
            inc.alerts.append(a)
            inc.last_alert_at = ts
            inc.pending_since = inc.pending_since or ts
            if a.severity == "critical" and key not in urgent:
                urgent.append(key)
        for key in sorted(urgent):
            out.append(self._send(self._open[key], ts, "critical"))
        return out

    # ---------- the clock ----------
    def tick(self, ts: datetime) -> list[Dispatch]:
        out = self._correlate(ts) + self._link_patterns(ts)
        if self._power_may_be_spreading(ts):
            return out                                  # wait and see before sending the rest
        out += [self._send(inc, ts, "update" if inc.reported else "initial")
                for inc in self._open.values()
                if inc.pending_since and (ts - inc.pending_since).total_seconds() >= self.wait_s]
        return out

    def flush(self, ts: datetime) -> list[Dispatch]:
        """End of stream: settle any cross-system question, then send whatever is still waiting."""
        out = self._correlate(ts, force=True) + self._link_patterns(ts)
        out += [self._send(inc, ts, "update" if inc.reported else "initial")
                for inc in self._open.values() if inc.pending_since]
        return out

    # ---------- cross-system ----------
    def _power_may_be_spreading(self, ts: datetime) -> bool:
        return any(inc.system == "electricity" and not inc.xsy_checked and not inc.absorbed
                   and (ts - inc.first_at).total_seconds() < XSY_WINDOW_S
                   for inc in self._open.values())

    def _correlate(self, ts: datetime, force: bool = False) -> list[Dispatch]:
        out = []
        for power in [i for i in self._open.values() if i.system == "electricity"
                      and not i.xsy_checked and not i.absorbed]:
            if not force and (ts - power.first_at).total_seconds() < XSY_WINDOW_S:
                continue
            power.xsy_checked = True
            live = [i for i in self._open.values() if not i.absorbed and i.system != "monitoring"]
            merged = [m for m in correlate([i.snapshot() for i in live]) if m.system == "cross-system"]
            if not merged:
                continue
            cross = merged[0]
            for inc in live:       # the members are now part of the cross-system incident
                if all(a in cross.alerts for a in inc.alerts):
                    inc.absorbed, inc.pending_since, inc.reported = True, None, True
            out.append(self._run(cross, ts, "cross-system"))
        return out

    def _link_patterns(self, ts: datetime) -> list[Dispatch]:
        """Known cause -> effect pairs (cooling -> machine heat, air -> line stop, water -> defects)."""
        live = [i for i in self._open.values() if not i.absorbed and i.system not in ("monitoring", "cross-system")]
        out = []
        for cross in [m for m in link_patterns([i.snapshot() for i in live]) if m.system == "cross-system"]:
            for inc in live:
                if all(a in cross.alerts for a in inc.alerts):
                    inc.absorbed, inc.pending_since, inc.reported = True, None, True
            out.append(self._run(cross, ts, "cross-system"))
        return out

    # ---------- hand over to the agent ----------
    def _send(self, inc: _Open, ts: datetime, reason: str) -> Dispatch:
        inc.pending_since, inc.reported = None, True
        return self._run(inc.snapshot(), ts, reason)       # a snapshot: later alerts don't change it

    def _run(self, incident: Incident, ts: datetime, reason: str) -> Dispatch:
        def job():
            report = self.router.handle_incident(incident)
            if self.store is not None:
                self.store.save(report, reason=reason, at=ts)
            if self.notifier is not None and (reason in ("critical", "cross-system")
                                              or any(a.severity == "critical" for a in incident.alerts)):
                try:
                    self.notifier.send(*report_message(report, reason))
                except Exception:
                    pass
            return report

        if self.runner is not None:
            return Dispatch(ts, reason, self.runner.submit(job, critical=(reason == "critical")))
        done: Future = Future()
        done.set_result(job())
        return Dispatch(ts, reason, done)
