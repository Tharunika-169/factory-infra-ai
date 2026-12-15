"""Plant-wide agent: explains an incident that spans several systems.

Code works out the timeline (which system alarmed first and when) and whether a power
event is present; the LLM turns that into 'what is the root cause and what to do first'.
"""
from agents.base import Analysis, BaseAgent
from agents.incident import Incident, routing_system

# when two systems alarm at the same moment, the one UPSTREAM is the likelier cause
UPSTREAM_FIRST = ["electricity", "water", "temperature", "machinery", "monitoring"]


class CrossSystemAgent(BaseAgent):
    system = "cross-system"
    role = "plant-wide incident coordinator"

    def analyze(self, incident: Incident) -> Analysis:
        by_system: dict[str, list] = {}
        for a in incident.alerts:
            by_system.setdefault(routing_system(a), []).append(a)

        def order(system):
            first = min(a.raised_at for a in by_system[system])
            rank = UPSTREAM_FIRST.index(system) if system in UPSTREAM_FIRST else len(UPSTREAM_FIRST)
            return first, rank

        systems = sorted(by_system, key=order)
        earliest = systems[0]
        first_alert = min(by_system[earliest], key=lambda a: a.raised_at)
        power = "electricity" in by_system
        lines = [f"Incident {incident.incident_id}: alarms in {len(systems)} systems "
                 f"({', '.join(systems)}), {len(incident.alerts)} alerts in total"]
        for s in systems:
            alerts = by_system[s]
            t = min(a.raised_at for a in alerts)
            places = sorted({a.location for a in alerts})
            lines.append(f"{s}: first alert {t:%H:%M:%S}, {len(alerts)} alerts at {'; '.join(places)}")
        lines.append(f"Earliest event: {earliest} ({first_alert.location})")
        lines.append(f"Power event present: {'yes' if power else 'no'}")
        query = "multiple systems alarm together earliest " + earliest
        if power:
            query += " power failure outage feeder breaker pumps burners"
        return Analysis("\n".join(lines),
                        f"Multiple systems (earliest event: {first_alert.location})", query)
