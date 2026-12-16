"""Cross-system correlation: one cause, many alarms.

A power failure stops pumps and burners, so water, temperature (and more) all alarm
within minutes. Treated separately that is several confusing incidents; the engineer
needs ONE: "power failed, the rest is a result" (catalogue XSY-01).

Two kinds of link (EXAMPLE numbers, to tune):
  1. PATTERNS: a known cause followed by a known effect (cooling -> machine heat, air -> line stop,
     water quality -> paint defects). Catalogue XSY-02..04.
  2. Power: if there is a power (electricity) incident and incidents
from at least MIN_SYSTEMS different systems, power included, start within WINDOW_S of it,
merge them into a single 'cross-system' incident. Frozen-sensor (monitoring) incidents
are left out: they are instrument problems, not plant systems.
"""
import json
from dataclasses import dataclass
from pathlib import Path

from agents.incident import Incident

XSY_WINDOW_S = 300
MIN_SYSTEMS = 3
SKIP = {"monitoring", "cross-system"}


@dataclass(frozen=True)
class Pattern:
    """'A, then B soon after' for two named groups of sensors (EXAMPLE pairs, to tune)."""
    name: str
    cause: tuple[str, ...]      # sensor-id prefixes of the cause
    effect: tuple[str, ...]     # sensor-id prefixes of the effect
    gap_s: int = 900            # the effect must start within this long after the cause


LINKS_FILE = Path(__file__).resolve().parent.parent / "config" / "causal_links.json"


def load_patterns(path: Path = LINKS_FILE) -> tuple[Pattern, ...]:
    """Known cause -> effect pairs live in config/causal_links.json, so process engineers can
    add one without touching code: [{"name", "cause": [prefixes], "effect": [prefixes], "gap_s"}]."""
    items = json.loads(Path(path).read_text())
    if not isinstance(items, list):
        raise ValueError("causal links file must hold a list")
    out = []
    for item in items:
        missing = {"name", "cause", "effect"} - item.keys()
        if missing or not item["cause"] or not item["effect"]:
            raise ValueError(f"causal link needs name, cause and effect: {item}")
        out.append(Pattern(item["name"], tuple(item["cause"]), tuple(item["effect"]),
                           int(item.get("gap_s", 900))))
    return tuple(out)


PATTERNS = load_patterns()


def _touches(incident: Incident, prefixes: tuple[str, ...]) -> bool:
    return any(a.sensor_id.startswith(prefixes) for a in incident.alerts)


def _merge(members: list[Incident], anchor: Incident) -> Incident:
    alerts = tuple(sorted((a for i in members for a in i.alerts), key=lambda a: a.raised_at))
    return Incident(f"INC-xsy-{anchor.first_raised:%Y%m%d-%H%M%S}", "cross-system", alerts, "Multiple systems")


def link_patterns(incidents: list[Incident]) -> list[Incident]:
    for pattern in PATTERNS:
        causes = [i for i in incidents if i.system != "cross-system" and _touches(i, pattern.cause)]
        if not causes:
            continue
        cause = min(causes, key=lambda i: i.started_at)
        effects = [i for i in incidents if i is not cause and i.system != "cross-system"
                   and _touches(i, pattern.effect)
                   and 0 <= (i.started_at - cause.started_at).total_seconds() <= pattern.gap_s]
        if effects:
            members = [cause] + effects
            incidents = [i for i in incidents if i not in members] + [_merge(members, cause)]
    return incidents


def correlate(incidents: list[Incident], window_s: int = XSY_WINDOW_S,
              min_systems: int = MIN_SYSTEMS) -> list[Incident]:
    incidents = link_patterns(incidents)
    power = [i for i in incidents if i.system == "electricity"]
    if not power:
        return incidents
    anchor = min(power, key=lambda i: i.first_raised)
    cluster = [i for i in incidents if i.system not in SKIP
               and abs((i.first_raised - anchor.first_raised).total_seconds()) <= window_s]
    if len({i.system for i in cluster}) < min_systems:
        return incidents
    return [i for i in incidents if i not in cluster] + [_merge(cluster, anchor)]
