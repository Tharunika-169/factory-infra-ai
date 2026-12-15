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
from detector.alert import Alert

RUNBOOK_ROOT = Path(__file__).resolve().parent / "runbooks"


class Router:
    def __init__(self, agents: dict[str, BaseAgent]):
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


def _unhandled(incident: Incident, why: str) -> Report:
    places = sorted({a.location for a in incident.alerts})
    return Report(incident.incident_id, incident.system, problem=why,
                  location=" / ".join(places),
                  root_cause="Not diagnosed.",
                  recommended_steps=("Review this incident manually",),
                  evidence="; ".join(a.message for a in incident.alerts),
                  runbooks_used=(), llm_ok=False)


def build_router(llm: LLM, source: DataSource, runbook_root: Path = RUNBOOK_ROOT) -> Router:
    def books(name):
        return RunbookStore.from_folder(runbook_root / name)

    return Router({
        "water": WaterAgent(llm, source, books("water")),
        "electricity": SensorAgent("electricity", "electrical-systems expert", llm, source, books("electricity")),
        "temperature": SensorAgent("temperature", "process-heating expert", llm, source, books("temperature")),
        "machinery": SensorAgent("machinery", "machinery-reliability expert", llm, source, books("machinery")),
        "monitoring": MonitoringAgent(llm, source, books("monitoring")),
        "cross-system": CrossSystemAgent(llm, source, books("cross_system")),
    })
