"""The Water Agent: turns a water incident into a Report an engineer can act on.

    1. fetch    pressure + flow before the problem and now          (plain code)
    2. locate   read the pressure pattern along the pipe            (plain code)
    3. RAG      find matching runbooks                              (plain code)
    4. LLM      explain where / why / what next                     (the only AI step)
    5. report   needs engineer approval

Locating is done in code because it is exact and testable. The LLM is given the
facts and the runbooks and writes the explanation.
"""
import json
import statistics
from dataclasses import dataclass
from datetime import timedelta

from agents import water_config as cfg
from agents.data_source import DataSource
from agents.incident import Incident
from agents.llm import LLM
from agents.rag import RunbookStore
from agents.report import Report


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


class WaterAgent:
    def __init__(self, llm: LLM, source: DataSource, runbooks: RunbookStore):
        self.llm, self.source, self.runbooks = llm, source, runbooks

    # ---------- main entry ----------
    def investigate(self, incident: Incident) -> Report:
        if incident.system != "water":
            raise ValueError(f"WaterAgent got a {incident.system!r} incident")
        line_name, line = self._find_line(incident)
        loc = self._locate(incident, line)
        evidence = self._evidence(incident, line_name, loc)
        books = self.runbooks.retrieve(self._query(loc), k=2)
        prompt = self._prompt(evidence, books)
        answer = self._ask_llm(prompt)

        titles = tuple(b.title for b in books)
        if answer is None:   # LLM failed twice: still give the engineer the facts
            return Report(incident.incident_id, "water",
                          problem="Water problem detected (LLM diagnosis unavailable)",
                          location=f"{line_name} - {loc.segment}",
                          root_cause="Not diagnosed: LLM output could not be used. See evidence and runbooks.",
                          recommended_steps=tuple(f"Follow runbook: {t}" for t in titles),
                          evidence=evidence, runbooks_used=titles, llm_ok=False)
        return Report(incident.incident_id, "water",
                      problem=str(answer["problem"]), location=str(answer["location"]),
                      root_cause=str(answer["root_cause"]),
                      recommended_steps=tuple(str(s) for s in answer["recommended_steps"]),
                      evidence=evidence, runbooks_used=titles)

    # ---------- step 1 + 2: fetch and locate ----------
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

    # ---------- step 3 + 4: RAG and LLM ----------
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

    def _prompt(self, evidence: str, books) -> str:
        docs = "\n\n".join(f"--- Runbook: {b.title} ---\n{b.text}" for b in books) or "(no runbook matched)"
        return (
            "You are the water-systems expert for a car factory. An engineer will review your answer.\n"
            "Use ONLY the facts and runbooks below. If unsure, say so in root_cause.\n\n"
            f"FACTS\n{evidence}\n\nRUNBOOKS\n{docs}\n\n"
            'Reply with JSON only, with exactly these keys:\n'
            '{"problem": str, "location": str, "root_cause": str, "recommended_steps": [str, ...]}')

    def _ask_llm(self, prompt: str) -> dict | None:
        for attempt in range(2):
            text = self.llm.complete(prompt if attempt == 0 else
                                     prompt + "\n\nYour last reply was not valid JSON. Reply with JSON only.")
            data = _parse(text)
            if data is not None:
                return data
        return None


_KEYS = {"problem", "location", "root_cause", "recommended_steps"}


def _parse(text: str) -> dict | None:
    try:
        data = json.loads(text[text.index("{"): text.rindex("}") + 1])
    except ValueError:
        return None
    if not isinstance(data, dict) or not _KEYS <= data.keys() or not isinstance(data["recommended_steps"], list):
        return None
    return data
