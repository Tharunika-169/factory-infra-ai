"""Cross-system correlation: one cause, many alarms.

A power failure stops pumps and burners, so water, temperature (and more) all alarm
within minutes. Treated separately that is several confusing incidents; the engineer
needs ONE: "power failed, the rest is a result" (catalogue XSY-01).

Rule (EXAMPLE numbers, to tune): if there is a power (electricity) incident and incidents
from at least MIN_SYSTEMS different systems, power included, start within WINDOW_S of it,
merge them into a single 'cross-system' incident. Frozen-sensor (monitoring) incidents
are left out: they are instrument problems, not plant systems.
"""
from agents.incident import Incident

XSY_WINDOW_S = 300
MIN_SYSTEMS = 3
SKIP = {"monitoring", "cross-system"}


def correlate(incidents: list[Incident], window_s: int = XSY_WINDOW_S,
              min_systems: int = MIN_SYSTEMS) -> list[Incident]:
    power = [i for i in incidents if i.system == "electricity"]
    if not power:
        return incidents
    anchor = min(power, key=lambda i: i.first_raised)
    cluster = [i for i in incidents if i.system not in SKIP
               and abs((i.first_raised - anchor.first_raised).total_seconds()) <= window_s]
    if len({i.system for i in cluster}) < min_systems:
        return incidents
    alerts = tuple(sorted((a for i in cluster for a in i.alerts), key=lambda a: a.raised_at))
    merged = Incident(f"INC-xsy-{anchor.first_raised:%Y%m%d-%H%M%S}", "cross-system", alerts, "Multiple systems")
    return [i for i in incidents if i not in cluster] + [merged]
