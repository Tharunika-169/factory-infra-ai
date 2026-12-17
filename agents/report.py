"""The Report an agent hands to the engineer."""
from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Report:
    incident_id: str
    system: str
    problem: str
    location: str
    root_cause: str
    recommended_steps: tuple[str, ...]
    evidence: str                        # facts computed by code, shown to the engineer
    runbooks_used: tuple[str, ...]
    llm_ok: bool = True                  # False = LLM failed, report is code-only
    needs_approval: bool = True          # the AI never acts on its own
    warnings: tuple[str, ...] = ()       # e.g. the LLM disagreed with the code's location
    trace: tuple[str, ...] = ()          # what the LLM asked for while investigating (agentic mode), for the engineer

    def to_dict(self) -> dict:
        return asdict(self)
