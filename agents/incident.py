"""Incident: one real-world problem, which may have caused many alerts.

group_alerts() is the simple first version of what the router (M4) will do:
alerts of the same system that arrive close together belong to one incident.
"""
from dataclasses import dataclass
from datetime import datetime

from detector.alert import Alert

DEFAULT_GAP_S = 600   # alerts more than 10 minutes apart are different incidents (example)


@dataclass(frozen=True)
class Incident:
    incident_id: str
    system: str
    alerts: tuple[Alert, ...]

    @property
    def started_at(self) -> datetime:
        return min(a.started_at for a in self.alerts)

    @property
    def raised_at(self) -> datetime:
        return max(a.raised_at for a in self.alerts)

    @property
    def sensor_ids(self) -> tuple[str, ...]:
        return tuple(sorted({a.sensor_id for a in self.alerts}))


def group_alerts(alerts: list[Alert], gap_s: int = DEFAULT_GAP_S) -> list[Incident]:
    incidents: list[Incident] = []
    by_system: dict[str, list[Alert]] = {}
    for a in sorted(alerts, key=lambda a: a.raised_at):
        by_system.setdefault(a.system, []).append(a)

    for system, group in by_system.items():
        batch = [group[0]]
        for a in group[1:]:
            if (a.raised_at - batch[-1].raised_at).total_seconds() > gap_s:
                incidents.append(_make(system, batch, len(incidents)))
                batch = []
            batch.append(a)
        incidents.append(_make(system, batch, len(incidents)))
    return sorted(incidents, key=lambda i: i.raised_at)


def _make(system: str, batch: list[Alert], n: int) -> Incident:
    return Incident(f"INC-{system}-{n + 1:03d}", system, tuple(batch))
