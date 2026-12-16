"""A specialist for systems where each problem shows up on one sensor
(electricity, temperature, machinery, monitoring).

For every alerting sensor the code works out, from the data:
    typical value (median of the hour before), peak, latest, and the SHAPE:
        sudden   a fast jump (a 'rate' alert was raised)
        gradual  a slow drift or trend
        frozen   the value stopped changing
    and whether it has recovered. These facts go to the LLM and become search words.
"""
import statistics
from datetime import timedelta

from agents.base import Analysis, BaseAgent
from agents.incident import Incident

BASELINE_S = 3600       # typical value = median of the hour before the problem...
BASELINE_GAP_S = 300    # ...ending 5 minutes before it (so a slow drift doesn't pollute it)
STEP_LOOKBACK_S = 60    # a 'step' is judged from a minute before the alert...
STEP_READINGS = 3       # ...as the biggest change over this many readings (about 30 s)
STEP_FRACTION = 0.5     # a jump of half the whole excursion or more = sudden (EXAMPLE, to tune)


def _has_step(values: list[float], excursion: float) -> bool:
    if excursion <= 0 or len(values) <= STEP_READINGS:
        return False
    biggest = max(abs(values[i + STEP_READINGS] - values[i]) for i in range(len(values) - STEP_READINGS))
    return biggest >= STEP_FRACTION * excursion


class SensorAgent(BaseAgent):
    def __init__(self, system: str, role: str, llm, source, runbooks, location_suffix: str = ""):
        super().__init__(llm, source, runbooks)
        self.system, self.role, self.location_suffix = system, role, location_suffix

    def analyze(self, incident: Incident) -> Analysis:
        by_sensor: dict[str, list] = {}
        for a in incident.alerts:
            by_sensor.setdefault(a.sensor_id, []).append(a)

        alerts = "; ".join(f"{a.sensor_id} {a.rule}" for a in incident.alerts)
        lines = [f"Incident {incident.incident_id} on {self.system}",
                 f"Alerts ({len(incident.alerts)}): {alerts}"]
        words, places = [self.system], []

        for sensor_id, alerts_ in by_sensor.items():
            first = alerts_[0]
            places.append(first.location + self.location_suffix)
            words.append(first.metric)
            words.append(first.location)      # the place is part of what the runbook describes
            line, extra = self._describe(sensor_id, alerts_, incident)
            lines.append(line)
            words.extend(extra)
        places = list(dict.fromkeys(places))          # same place named once
        return Analysis("\n".join(lines), " / ".join(places), " ".join(words), incident.sensor_ids)

    def _describe(self, sensor_id, alerts, incident):
        first = alerts[0]
        rules = {a.rule for a in alerts}
        start = min(a.started_at for a in alerts)
        typical_values = self.source.window(sensor_id, start - timedelta(seconds=BASELINE_S),
                                            start - timedelta(seconds=BASELINE_GAP_S))
        typical = statistics.median(typical_values) if typical_values else None
        values = self.source.window(sensor_id, start, incident.raised_at)
        latest = values[-1]
        unit, name = first.unit, f"{first.location} {first.metric}"

        if "nodata" in rules:
            return (f"{name}: no readings for {int(first.limit)} s since {start:%H:%M:%S}; shape: silent",
                    ["no data offline silent missing signal readings stopped"])

        if "flatline" in rules:
            t = f" (typical {typical:.1f})" if typical is not None else ""
            return (f"{name}: frozen at {latest:.1f} {unit}{t}; shape: frozen",
                    ["frozen stuck unchanged flatline sensor"])

        shape = "sudden" if "rate" in rules else "gradual"
        if typical is None:
            return f"{name}: latest {latest:.1f} {unit}, no baseline available; shape: {shape}", []
        peak = max(values, key=lambda v: abs(v - typical))
        if shape == "gradual" and _has_step(self.source.window(
                sensor_id, start - timedelta(seconds=STEP_LOOKBACK_S), incident.raised_at), abs(peak - typical)):
            shape = "sudden"        # no rate rule on this sensor, but the data jumped
        recovered = abs(latest - typical) <= 0.5 * abs(peak - typical)
        words = ["high above" if peak > typical else "low below"]
        trend = "rising" if peak > typical else "falling"
        words.append("sudden jump spike" if shape == "sudden" else f"gradual drift trend slowly {trend} worsening")
        words.append("temporary returned back to normal" if recovered else "persistent still abnormal")
        state = "back to normal" if recovered else "still abnormal"
        return (f"{name}: typical {typical:.1f}, peak {peak:.1f} ({peak - typical:+.1f}), "
                f"latest {latest:.1f} {unit} ({state}); shape: {shape}", words)
