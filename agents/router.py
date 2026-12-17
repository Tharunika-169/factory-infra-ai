"""The Router: alerts in, reports out.

    alerts ─► group into incidents ─► pick the agent for each incident's system ─► Report

If no agent exists for a system, or an agent crashes, the router still returns a
Report (flagged llm_ok=False) so one broken agent never hides the other incidents.
"""
from pathlib import Path

from agents.base import BaseAgent
from agents.correlation import correlate
from agents.cross_system_agent import CrossSystemAgent
from agents.data_source import DataSource
from agents.incident import Incident, group_alerts
from agents.llm import LLM
from agents.monitoring_agent import MonitoringAgent
from agents.rag import RunbookStore
from agents.report import Report
from agents.sensor_agent import SensorAgent
from agents.water_agent import WaterAgent
from agents.water_config import LINES
from detector.alert import Alert

RUNBOOK_ROOT = Path(__file__).resolve().parent / "runbooks"


class WaterDesk:
    """Water incidents: the line-3 pressure agent when line-3 pressure/flow sensors are involved,
    otherwise the generic sensor agent (pumps, tanks, water quality, cooling water ...)."""
    system = "water"

    def __init__(self, line_agent: BaseAgent, general_agent: BaseAgent):
        self.line_agent, self.general_agent = line_agent, general_agent
        self._line_sensors = {sid for line in LINES.values()
                              for sid in [label[0] for label in line["pressure"]] + [line["flow"]]}

    def investigate(self, incident: Incident) -> Report:
        agent = self.line_agent if set(incident.sensor_ids) & self._line_sensors else self.general_agent
        return agent.investigate(incident)


class Router:
    def __init__(self, agents: dict[str, BaseAgent]):   # anything with .investigate(incident)
        self.agents = agents

    def handle(self, alerts: list[Alert]) -> list[Report]:
        return [self.handle_incident(i) for i in correlate(group_alerts(alerts))]

    def handle_incident(self, incident: Incident) -> Report:
        agent = self.agents.get(incident.system)
        if agent is None:
            return _unhandled(incident, f"No agent available for system '{incident.system}'")
        try:
            return agent.investigate(incident)
        except Exception as e:   # keep the other incidents flowing
            return _unhandled(incident, f"Agent error: {type(e).__name__}: {e}")


def set_agentic(router: "Router", on: bool = True, max_tool_calls: int = 4, llm_led: bool = False) -> None:
    """Let every agent's LLM ask for more data through read-only tools (default off: predictable).
    llm_led=True: the LLM is the boss; it must look things up itself and the code only checks its answer."""
    for agent in router.agents.values():
        for a in (agent, getattr(agent, "line_agent", None), getattr(agent, "general_agent", None)):
            if isinstance(a, BaseAgent):
                a.agentic, a.max_tool_calls, a.llm_led = on, max_tool_calls, (on and llm_led)


def attach_memory(router: "Router", store) -> None:
    """Give every agent the ReportStore so past engineer decisions reach the LLM prompt."""
    for agent in router.agents.values():
        for a in (agent, getattr(agent, "line_agent", None), getattr(agent, "general_agent", None)):
            if isinstance(a, BaseAgent):
                a.memory = store


def _unhandled(incident: Incident, why: str) -> Report:
    places = sorted({a.location for a in incident.alerts})
    return Report(incident.incident_id, incident.system, problem=why,
                  location=" / ".join(places),
                  root_cause="Not diagnosed.",
                  recommended_steps=("Review this incident manually",),
                  evidence="; ".join(a.message for a in incident.alerts),
                  runbooks_used=(), llm_ok=False)


def build_router(llm: LLM, source: DataSource, runbook_root: Path = RUNBOOK_ROOT, embedder=None) -> Router:
    """embedder: None = BM25 word search only; an embedder (agents/embeddings.py) turns on hybrid search."""
    def books(name):
        return RunbookStore.from_folder(runbook_root / name, embedder)

    return Router({
        "water": WaterDesk(WaterAgent(llm, source, books("water")),
                           SensorAgent("water", "water-systems expert", llm, source, books("water"))),
        "effluent": SensorAgent("effluent", "effluent-treatment expert", llm, source, books("effluent")),
        "utilities": SensorAgent("utilities", "utilities expert (compressed air, HVAC, steam)", llm, source, books("utilities")),
        "safety": SensorAgent("safety", "industrial-safety expert (gas, fire)", llm, source, books("safety")),
        "quality": SensorAgent("quality", "quality-engineering expert", llm, source, books("quality")),
        "electricity": SensorAgent("electricity", "electrical-systems expert", llm, source, books("electricity")),
        "temperature": SensorAgent("temperature", "process-heating expert", llm, source, books("temperature")),
        "machinery": SensorAgent("machinery", "machinery-reliability expert", llm, source, books("machinery")),
        "monitoring": MonitoringAgent(llm, source, books("monitoring")),
        "cross-system": CrossSystemAgent(llm, source, books("cross_system")),
    })
