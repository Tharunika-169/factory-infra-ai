"""Incident: one real-world problem, which may have caused many alerts.

group_alerts() is the simple first version of what the router (M4) will do:
alerts of the same system that arrive close together belong to one incident.
"""
from dataclasses import dataclass
from datetime import datetime

from detector.alert import Alert

DEFAULT_GAP_S = 1800  # alerts more than 30 minutes apart are different incidents (example, to tune)


def routing_system(alert: Alert) -> str:
    """Which specialist should see this alert?

    Normally the sensor's own system. A frozen sensor is an instrument problem,
    whatever it measures, so it goes to monitoring.
    """
    return "monitoring" if alert.rule == "flatline" else alert.system


def asset_of(alert: Alert) -> str:
    """Which piece of plant the alert belongs to: the part of the location before ' - '.
    'Line 3 - P2' -> 'Line 3',  'Paint oven - zone 1' -> 'Paint oven'.
    Two problems in the same system but on different assets are different incidents."""
    return alert.location.split(" - ")[0].strip()


@dataclass(frozen=True)
class Incident:
    incident_id: str
    system: str
    alerts: tuple[Alert, ...]
    asset: str = ""

    @property
    def started_at(self) -> datetime:
        return min(a.started_at for a in self.alerts)

    @property
    def raised_at(self) -> datetime:
        return max(a.raised_at for a in self.alerts)

    @property
    def first_raised(self) -> datetime:
        return min(a.raised_at for a in self.alerts)

    @property
    def sensor_ids(self) -> tuple[str, ...]:
        return tuple(sorted({a.sensor_id for a in self.alerts}))


def group_alerts(alerts: list[Alert], gap_s: int = DEFAULT_GAP_S) -> list[Incident]:
    incidents: list[Incident] = []
    by_key: dict[tuple[str, str], list[Alert]] = {}
    for a in sorted(alerts, key=lambda a: a.raised_at):
        by_key.setdefault((routing_system(a), asset_of(a)), []).append(a)

    for (system, asset), group in by_key.items():
        batch = [group[0]]
        for a in group[1:]:
            if (a.raised_at - batch[-1].raised_at).total_seconds() > gap_s:
                incidents.append(_make(system, asset, batch, len(incidents)))
                batch = []
            batch.append(a)
        incidents.append(_make(system, asset, batch, len(incidents)))
    return sorted(incidents, key=lambda i: i.raised_at)


def _make(system: str, asset: str, batch: list[Alert], n: int) -> Incident:
    return Incident(f"INC-{system}-{n + 1:03d}", system, tuple(batch), asset)
