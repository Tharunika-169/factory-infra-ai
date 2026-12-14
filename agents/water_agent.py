"""The Water Agent: turns a water incident into a Report an engineer can act on.

    1. fetch    pressure + flow before the problem and now          (plain code)
    2. locate   read the pressure pattern along the pipe            (plain code)
    3. RAG      find matching runbooks                              (plain code)
    4. LLM      explain where / why / what next                     (the only AI step, in base.py)
    5. report   needs engineer approval

Locating is done in code because it is exact and testable. The LLM is given the
facts and the runbooks and writes the explanation.
"""
import statistics
from dataclasses import dataclass
from datetime import timedelta

from agents import water_config as cfg
from agents.base import Analysis, BaseAgent
from agents.incident import Incident


@dataclass(frozen=True)
class Locator:
    """What the pressure pattern says (computed by code)."""
    pattern: str            # blockage | drop_between | supply_side | no_collapse | unknown
    segment: str            # human text, e.g. "between P2 and P3"
    deltas: dict            # label -> change in bar versus normal
    flow_before: float | None
    flow_now: float | None


def locate(deltas: dict[str, float], labels: list[str]) -> tuple[str, str]:
    """deltas: pressure change per sensor label, in flow order. Returns (pattern, segment)."""
    collapsed = [i for i, lab in enumerate(labels) if deltas[lab] <= cfg.COLLAPSE_BAR]
    if not collapsed:
        return "no_collapse", "no pressure collapse found"
    if len(collapsed) == len(labels):
        return "supply_side", f"at or before {labels[0]} (pump / supply side)"
    first = collapsed[0]
    if first == 0:
        return "unknown", f"pressure collapsed at {labels[0]} but not everywhere"
    segment = f"between {labels[first - 1]} and {labels[first]}"
    built_up = deltas[labels[first - 1]] >= cfg.RISE_BAR
    return ("blockage" if built_up else "drop_between"), segment


class WaterAgent(BaseAgent):
    system = "water"
    role = "water-systems expert"

    def analyze(self, incident: Incident) -> Analysis:
        line_name, line = self._find_line(incident)
        loc = self._locate(incident, line)
        return Analysis(evidence=self._evidence(incident, line_name, loc),
                        location=f"{line_name} - {loc.segment}",
                        rag_query=self._query(loc))

    # ---------- fetch and locate ----------
    def _find_line(self, incident: Incident):
        for name, line in cfg.LINES.items():
            ids = {s for s, _ in line["pressure"]} | {line["flow"]}
            if ids & set(incident.sensor_ids):
                return name, line
        raise ValueError(f"no known water line for sensors {incident.sensor_ids}")

    def _mean(self, sensor_id, start, end):
        values = self.source.window(sensor_id, start, end)
        return statistics.fmean(values) if values else None

    def _locate(self, incident: Incident, line) -> Locator:
        before = (incident.started_at - timedelta(seconds=cfg.BASELINE_S),
                  incident.started_at - timedelta(seconds=1))
        now = (incident.raised_at - timedelta(seconds=cfg.NOW_S), incident.raised_at)
        labels = [lab for _, lab in line["pressure"]]
        deltas = {}
        for sensor_id, label in line["pressure"]:
            b, n = self._mean(sensor_id, *before), self._mean(sensor_id, *now)
            if b is None or n is None:
                return Locator("unknown", "not enough data to locate", {}, None, None)
            deltas[label] = round(n - b, 2)
        pattern, segment = locate(deltas, labels)
        return Locator(pattern, segment, deltas,
                       self._mean(line["flow"], *before), self._mean(line["flow"], *now))

    # ---------- facts and search words ----------
    def _evidence(self, incident: Incident, line_name: str, loc: Locator) -> str:
        alerts = "; ".join(f"{a.sensor_id} {a.rule}" for a in incident.alerts)
        lines = [f"Incident {incident.incident_id} on water {line_name}",
                 f"Alerts ({len(incident.alerts)}): {alerts}"]
        if loc.deltas:
            changes = ", ".join(f"{k} {v:+.2f}" for k, v in loc.deltas.items())
            lines.append(f"Pressure change vs normal (bar): {changes}")
        if loc.flow_before is not None and loc.flow_now is not None:
            lines.append(f"Flow: {loc.flow_before:.1f} -> {loc.flow_now:.1f} L/min")
        lines.append(f"Pattern: {loc.pattern}")
        lines.append(f"Suspected segment: {loc.segment}")
        return "\n".join(lines)

    def _query(self, loc: Locator) -> str:
        words = []
        if loc.flow_before and loc.flow_now is not None and loc.flow_now < 0.2 * loc.flow_before:
            words.append("flow stopped zero")
        if loc.pattern == "blockage":
            words.append("upstream pressure rises builds up downstream pressure collapses low")
        elif loc.pattern == "supply_side":
            words.append("pressure low at every sensor including the first pump")
        elif loc.pattern == "drop_between":
            words.append("pressure drops downstream, no build-up upstream")
        return " ".join(words)
