"""Layer C: how good is a REAL LLM on our scenarios?

For each scenario we run the whole chain and score the report against the answer key:

  json_ok      the LLM gave a usable reply (otherwise the agent fell back to the code-only report)
  location_ok  the report's location equals the answer key (set by code, so this checks the plumbing)
  agreed       the LLM did not contradict the code's location (no warning)
  cause_ok     the root cause or steps mention the key word of the true cause
  runbook_ok   the right runbook was retrieved first (code, not LLM)
  cited_ok     the recommended steps stay safe: nothing says to act without approval is checked by eye

`cause_ok` is a keyword check, so it is a floor, not a judge: read the printed reports too.
"""
from dataclasses import dataclass

from agents.data_source import ListDataSource
from agents.router import build_router
from detector.detector import detect
from simulator.scenarios import run_scenario


@dataclass(frozen=True)
class Score:
    scenario: str
    reports: int
    json_ok: bool
    location_ok: bool
    agreed: bool
    cause_ok: bool
    runbook_ok: bool
    problem: str = ""
    root_cause: str = ""

    @property
    def passed(self) -> bool:
        return self.reports >= 1 and self.json_ok and self.location_ok and self.cause_ok and self.runbook_ok


def evaluate(scenario_id: str, llm, expected: tuple[str, str], seed: int = 0, agentic: bool = False, llm_led: bool = False) -> Score:
    runbook, word = expected
    run = run_scenario(scenario_id, seed=seed)
    router = build_router(llm, ListDataSource(run.readings))
    if agentic or llm_led:
        from agents.router import set_agentic
        set_agentic(router, max_tool_calls=6 if llm_led else 4, llm_led=llm_led)
    reports = router.handle(detect(run.readings))
    final = reports[-1] if reports else None
    if final is None:
        return Score(scenario_id, 0, False, False, False, False, False)
    text = (final.root_cause + " " + " ".join(final.recommended_steps) + " " + final.problem).lower()
    return Score(scenario_id, len(reports), final.llm_ok, final.location == run.truth.location,
                 not final.warnings, word.lower() in text, bool(final.runbooks_used) and final.runbooks_used[0] == runbook,
                 final.problem, final.root_cause)


def summarize(scores: list[Score]) -> str:
    n = len(scores) or 1
    def pct(f): return f"{100 * sum(1 for s in scores if f(s)) / n:5.1f}%"
    return "\n".join([
        f"scenarios evaluated : {len(scores)}",
        f"usable LLM reply    : {pct(lambda s: s.json_ok)}",
        f"location correct    : {pct(lambda s: s.location_ok)}",
        f"LLM agreed on place : {pct(lambda s: s.agreed)}",
        f"runbook retrieved   : {pct(lambda s: s.runbook_ok)}",
        f"cause keyword found : {pct(lambda s: s.cause_ok)}",
        f"ALL checks passed   : {pct(lambda s: s.passed)}"])
