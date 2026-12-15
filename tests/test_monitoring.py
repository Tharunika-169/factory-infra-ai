import pytest

from agents.data_source import ListDataSource
from agents.llm import FakeLLM
from agents.monitoring_agent import MonitoringAgent
from agents.rag import RunbookStore
from agents.router import RUNBOOK_ROOT, build_router
from detector.detector import detect
from simulator.engine import simulate
from simulator.factory import build_factory
from simulator.models import Fault
from simulator.scenarios import (DEFAULT_DURATION_S, DEFAULT_FAULT_START_S, DEFAULT_START,
                                 DEFAULT_STEP_S, run_scenario)
from tests.fakes import diagnose_generic


def frozen_run(*sensor_ids, seed=0):
    faults = [Fault("flatline", s, DEFAULT_FAULT_START_S) for s in sensor_ids]
    return simulate(build_factory(), faults, DEFAULT_START, DEFAULT_DURATION_S, DEFAULT_STEP_S, seed)


def report_for(readings, llm=None, source_readings=None):
    router = build_router(llm or FakeLLM(diagnose_generic), ListDataSource(source_readings or readings))
    reports = router.handle(detect(readings))
    assert len(reports) == 1 and reports[0].system == "monitoring", [(r.system, r.problem) for r in reports]
    return reports[0]


# ---------- the check ----------

def test_one_frozen_oven_sensor_is_a_sensor_fault_because_the_neighbour_still_moves():
    r = report_for(run_scenario("MON-02", seed=0).readings)
    assert "TMP-OVEN-Z2" in r.evidence and "still moving" in r.evidence
    assert "Verdict: sensor fault likely" in r.evidence
    assert r.runbooks_used[0] == "Stuck (frozen) sensor"


def test_frozen_pressure_sensor_uses_its_pipe_neighbours():
    r = report_for(frozen_run("WTR-L3-P2"))
    assert "Verdict: sensor fault likely" in r.evidence
    assert all(n in r.evidence for n in ("WTR-L3-P1", "WTR-L3-P3", "WTR-L3-P4"))
    assert r.location == "Line 3 - P2 sensor"


def test_two_neighbours_frozen_together_point_to_a_shared_cause():
    r = report_for(frozen_run("TMP-OVEN-Z1", "TMP-OVEN-Z2"))
    assert r.evidence.count("also frozen") == 2
    assert "suspect a shared cause" in r.evidence and "Verdict: sensor fault" not in r.evidence
    assert r.runbooks_used[0] == "Several sensors frozen together"
    assert "gateway" in r.root_cause.lower()


def test_a_sensor_with_no_neighbours_gives_an_honest_cannot_tell():
    r = report_for(frozen_run("PWR-FEEDER2-KW"))
    assert "no neighbouring sensor is configured" in r.evidence and "cannot tell" in r.evidence
    assert r.runbooks_used[0] == "Stuck (frozen) sensor"


def test_missing_neighbour_data_is_not_mistaken_for_a_frozen_neighbour():
    readings = frozen_run("TMP-OVEN-Z1")
    only_z1 = [x for x in readings if x.sensor_id == "TMP-OVEN-Z1"]
    r = report_for(readings, source_readings=only_z1)
    assert "no data from neighbours" in r.evidence and "Verdict: cannot tell" in r.evidence


# ---------- the verdict reaches the LLM and survives an LLM failure ----------

def test_the_verdict_is_in_the_prompt_the_llm_sees():
    llm = FakeLLM(diagnose_generic)
    report_for(run_scenario("MON-02", seed=0).readings, llm)
    facts = llm.prompts[0].split("RUNBOOKS")[0]
    assert "Neighbour check for TMP-OVEN-Z1" in facts and "sensor fault likely" in facts


def test_report_still_carries_the_verdict_when_the_llm_fails():
    r = report_for(run_scenario("MON-02", seed=0).readings, FakeLLM("not json"))
    assert not r.llm_ok and "Verdict: sensor fault likely" in r.evidence


# ---------- other alerts are untouched ----------

def test_monitoring_agent_adds_nothing_for_non_frozen_alerts():
    run = run_scenario("WTR-01", seed=0)
    agent = MonitoringAgent(FakeLLM("{}"), ListDataSource(run.readings),
                            RunbookStore.from_folder(RUNBOOK_ROOT / "monitoring"))
    from agents.incident import group_alerts
    incident = group_alerts(detect(run.readings))[0]
    incident = type(incident)(incident.incident_id, "monitoring", incident.alerts)   # pretend it was routed here
    assert "Neighbour check" not in agent.analyze(incident).evidence


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_the_check_is_stable_across_seeds(seed):
    r = report_for(run_scenario("MON-02", seed=seed).readings)
    assert "Verdict: sensor fault likely" in r.evidence
