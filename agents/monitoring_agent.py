"""Monitoring agent: handles instrument problems, mainly frozen sensors.

A frozen sensor raises a question: is the SENSOR broken, or is the PROCESS just steady?
The code answers it by looking at the neighbours over the same time:

    a neighbour is still moving  -> sensor fault  (this one sensor is broken)
    neighbours are frozen too    -> common cause  (gateway / network / power, not one sensor)
    no usable neighbour          -> unknown       (compare by hand)

The verdict goes into the facts the LLM sees and into the report's evidence.
"""
from datetime import timedelta

from agents import monitoring_config as cfg
from agents.base import Analysis
from agents.incident import Incident
from agents.sensor_agent import SensorAgent


class MonitoringAgent(SensorAgent):
    def __init__(self, llm, source, runbooks):
        super().__init__("monitoring", "instrumentation expert", llm, source, runbooks,
                         location_suffix=" sensor")

    def analyze(self, incident: Incident) -> Analysis:
        base = super().analyze(incident)
        lines, words = [], []
        frozen: dict[str, list] = {}
        for a in incident.alerts:
            if a.rule == "flatline":
                frozen.setdefault(a.sensor_id, []).append(a)
        for sensor_id, alerts in frozen.items():
            start = min(a.started_at for a in alerts) - timedelta(seconds=cfg.LOOKBACK_S)
            verdict, text, extra = self._check(sensor_id, start, incident.raised_at)
            lines.append(f"Neighbour check for {sensor_id}: {text}")
            words.append(extra)
        if not lines:
            return base
        return Analysis(base.evidence + "\n" + "\n".join(lines), base.location,
                        base.rag_query + " " + " ".join(words), base.sensors)

    def _check(self, sensor_id: str, start, end) -> tuple[str, str, str]:
        neighbours = cfg.neighbours_of(sensor_id)
        if not neighbours:
            return ("unknown", "no neighbouring sensor is configured. Verdict: cannot tell if the "
                    "sensor or the process is steady; compare with a handheld reference.", "")
        moving, flat, missing = [], [], []
        for n in neighbours:
            values = self.source.window(n, start, end)
            if len(values) < cfg.MIN_READINGS:
                missing.append(n)
            elif len(set(values)) >= cfg.MOVING_MIN_DISTINCT:
                moving.append(f"{n} ({len(set(values))} different readings)")
            else:
                flat.append(n)
        if moving:
            return ("sensor_fault",
                    f"{', '.join(moving)} still moving over the same period. "
                    f"Verdict: sensor fault likely (the {sensor_id} sensor, not the process).",
                    "single sensor failed while neighbours still moving")
        if flat:
            return ("common_cause",
                    f"{', '.join(flat)} also frozen. Verdict: several sensors frozen together; "
                    "suspect a shared cause (gateway, network, power), not one sensor.",
                    "several sensors frozen together neighbours also frozen shared communication gateway network")
        return ("unknown", f"no data from neighbours ({', '.join(missing)}). Verdict: cannot tell.", "")
