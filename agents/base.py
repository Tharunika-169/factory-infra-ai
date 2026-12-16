"""Steps every specialist agent shares. A new agent only supplies analyze().

    analyze()  -> facts + location + a search query      (plain code, per agent)
    RAG        -> matching runbooks                      (shared)
    LLM        -> JSON diagnosis, retry once             (shared, the only AI step)
    fallback   -> code-only report if the LLM fails      (shared)
"""
import json
from dataclasses import dataclass

from agents.data_source import DataSource
from agents.incident import Incident
from agents.llm import LLM
from agents.rag import RunbookStore
from agents.report import Report


@dataclass(frozen=True)
class Analysis:
    evidence: str     # facts found by code (shown to the LLM and to the engineer)
    location: str     # where, as found by code
    rag_query: str    # words used to search the runbooks
    sensors: tuple = ()   # sensors that are alarming (matched against runbook 'Signature:' lines)


class BaseAgent:
    system: str = ""
    role: str = ""    # e.g. "water-systems expert", used in the prompt

    def __init__(self, llm: LLM, source: DataSource, runbooks: RunbookStore):
        self.llm, self.source, self.runbooks = llm, source, runbooks

    def analyze(self, incident: Incident) -> Analysis:
        raise NotImplementedError

    def investigate(self, incident: Incident) -> Report:
        if incident.system != self.system:
            raise ValueError(f"{type(self).__name__} got a {incident.system!r} incident")
        analysis = self.analyze(incident)
        books = self.runbooks.retrieve(analysis.rag_query, k=2, sensors=analysis.sensors)
        titles = tuple(b.title for b in books)
        answer = self._ask_llm(self._prompt(analysis, books))

        if answer is None:   # LLM failed twice: still give the engineer the facts
            return Report(incident.incident_id, self.system,
                          problem=f"Possible {self.system} problem (LLM diagnosis unavailable)",
                          location=analysis.location,
                          root_cause="Not diagnosed: LLM output could not be used. See evidence and runbooks.",
                          recommended_steps=tuple(f"Follow runbook: {t}" for t in titles)
                                            or ("Inspect the location manually",),
                          evidence=analysis.evidence, runbooks_used=titles, llm_ok=False)
        warnings = ()
        if _norm(str(answer["location"])) != _norm(analysis.location):
            warnings = (f"LLM said the location is '{answer['location']}' but the code found "
                        f"'{analysis.location}'. The code's location is shown.",)
        return Report(incident.incident_id, self.system,
                      problem=str(answer["problem"]), location=analysis.location,   # code is authoritative
                      root_cause=str(answer["root_cause"]),
                      recommended_steps=tuple(str(s) for s in answer["recommended_steps"]),
                      evidence=analysis.evidence, runbooks_used=titles, warnings=warnings)

    def _prompt(self, analysis: Analysis, books) -> str:
        docs = "\n\n".join(f"--- Runbook: {b.title} ---\n{b.text}" for b in books) or "(no runbook matched)"
        return (
            f"You are the {self.role} for a car factory. An engineer will review your answer.\n"
            "Use ONLY the facts and runbooks below. If unsure, say so in root_cause.\n\n"
            f"FACTS\n{analysis.evidence}\nLocation: {analysis.location}\n\nRUNBOOKS\n{docs}\n\n"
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


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


_KEYS = {"problem", "location", "root_cause", "recommended_steps"}


def _parse(text: str) -> dict | None:
    try:
        data = json.loads(text[text.index("{"): text.rindex("}") + 1])
    except ValueError:
        return None
    if not isinstance(data, dict) or not _KEYS <= data.keys() or not isinstance(data["recommended_steps"], list):
        return None
    return data
