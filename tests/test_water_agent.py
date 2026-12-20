import re
from pathlib import Path

import pytest

from agents import water_config as cfg
from agents.data_source import ListDataSource
from agents.incident import group_alerts
from agents.llm import FakeLLM
from agents.rag import RunbookStore
from agents.water_agent import WaterAgent, locate
from detector.detector import detect
from simulator.factory import WATER_PRESSURE_ORDER
from simulator.scenarios import run_scenario
from tests.fakes import diagnose_from_prompt

RUNBOOKS = Path(__file__).resolve().parents[1] / "agents" / "runbooks" / "water"
SEEDS = [0, 1, 2, 3, 4]
LABELS = ["P1", "P2", "P3", "P4"]


def make_agent(llm=None):
    run = run_scenario("WTR-01", seed=0)
    llm = llm or FakeLLM(diagnose_from_prompt)
    return WaterAgent(llm, ListDataSource(run.readings), RunbookStore.from_folder(RUNBOOKS)), run, llm


def water_incident(run):
    incidents = group_alerts(detect(run.readings))
    assert len(incidents) == 1
    return incidents[0]


# ---------- incidents ----------

def test_ten_alerts_become_one_water_incident():
    run = run_scenario("WTR-01", seed=0)
    alerts = detect(run.readings)
    assert len(alerts) > 5
    incident = water_incident(run)
    assert incident.system == "water" and len(incident.alerts) == len(alerts)


def test_alerts_far_apart_or_in_different_systems_are_separate_incidents():
    a = detect(run_scenario("PWR-01", seed=0).readings)       # electricity: 3 alerts over 20 min
    w = detect(run_scenario("WTR-01", seed=0).readings)
    systems = {i.system for i in group_alerts(a + w)}
    assert systems == {"electricity", "water"}
    assert len(group_alerts(a, gap_s=60)) > 1                 # small gap splits them


# ---------- locating (plain code) ----------

def test_config_matches_the_simulator_layout():
    assert [s for s, _ in cfg.LINES["Line 3"]["pressure"]] == WATER_PRESSURE_ORDER


def test_locate_blockage_between_p2_and_p3():
    pattern, segment = locate({"P1": 0.6, "P2": 0.6, "P3": -3.4, "P4": -3.1}, LABELS)
    assert (pattern, segment) == ("blockage", "between P2 and P3")


def test_locate_drop_without_upstream_buildup():
    pattern, segment = locate({"P1": 0.0, "P2": 0.0, "P3": -2.0, "P4": -2.0}, LABELS)
    assert (pattern, segment) == ("drop_between", "between P2 and P3")


def test_locate_everything_low_means_supply_side():
    pattern, _ = locate({"P1": -3.9, "P2": -3.7, "P3": -3.4, "P4": -3.1}, LABELS)
    assert pattern == "supply_side"


def test_locate_normal_pressures_find_nothing():
    pattern, _ = locate({"P1": 0.0, "P2": 0.05, "P3": -0.05, "P4": 0.0}, LABELS)
    assert pattern == "no_collapse"


# ---------- runbook search (RAG) ----------

def test_rag_finds_the_right_runbook():
    store = RunbookStore.from_folder(RUNBOOKS)
    top = lambda q: store.retrieve(q, k=1)[0].title
    assert "blockage" in top("flow stopped, upstream pressure builds up, downstream low").lower()
    assert "pump" in top("pressure low at every sensor including the first after the pump").lower()
    assert "leak" in top("pressure drops downstream, no build-up, possible leak").lower()


def test_rag_returns_nothing_for_unrelated_text():
    assert RunbookStore.from_folder(RUNBOOKS).retrieve("quarterly sales forecast") == []


# ---------- the agent, end to end with a FAKE LLM ----------

@pytest.mark.parametrize("seed", SEEDS)
def test_agent_finds_the_ground_truth_location(seed):
    run = run_scenario("WTR-01", seed=seed)
    agent = WaterAgent(FakeLLM(diagnose_from_prompt), ListDataSource(run.readings),
                       RunbookStore.from_folder(RUNBOOKS))
    report = agent.investigate(water_incident(run))
    assert report.location == run.truth.location          # "Line 3 - between P2 and P3"
    assert report.problem == run.truth.problem
    assert "strainer" in report.root_cause.lower()
    assert report.llm_ok and report.needs_approval


def test_prompt_contains_the_facts_and_the_runbook():
    agent, run, llm = make_agent()
    agent.investigate(water_incident(run))
    prompt = llm.prompts[0]
    assert "Suspected segment: between P2 and P3" in prompt
    assert re.search(r"Flow: 4\d\.\d -> 0\.\d L/min", prompt)
    assert "Runbook: Water line blockage or closed valve" in prompt
    assert "WTR-01" not in prompt and "root cause" not in prompt.split("RUNBOOKS")[0].lower()  # no answer key


def test_report_lists_runbooks_and_steps():
    agent, run, _ = make_agent()
    report = agent.investigate(water_incident(run))
    assert report.runbooks_used[0] == "Water line blockage or closed valve"
    assert report.recommended_steps and "Pattern: blockage" in report.evidence
    assert report.to_dict()["needs_approval"] is True


# ---------- when the LLM misbehaves ----------

GOOD = ('{"problem": "p", "location": "l", "root_cause": "c", "recommended_steps": ["s"]}')


def test_bad_json_is_retried_once():
    agent, run, llm = make_agent(FakeLLM(["sorry, here you go: blockage!", GOOD]))
    agent.verify_rounds = 0                      # this test is about bad JSON, not about the answer check
    report = agent.investigate(water_incident(run))
    assert report.llm_ok and report.problem == "p"
    assert len(llm.prompts) == 2 and "not valid JSON" in llm.prompts[1]


def test_json_wrapped_in_chatty_text_is_accepted():
    agent, run, _ = make_agent(FakeLLM("Sure! ```json\n" + GOOD + "\n``` Hope that helps."))
    assert agent.investigate(water_incident(run)).llm_ok


def test_llm_failing_twice_gives_a_code_only_report():
    agent, run, llm = make_agent(FakeLLM('{"problem": "missing the other keys"}'))
    report = agent.investigate(water_incident(run))
    assert not report.llm_ok and report.needs_approval
    assert report.location == "Line 3 - between P2 and P3"   # still located by code
    assert report.recommended_steps[0] == "Follow runbook: Water line blockage or closed valve"
    assert len(llm.prompts) == 2


def test_water_agent_refuses_other_systems():
    agent, _, _ = make_agent()
    power = group_alerts(detect(run_scenario("PWR-01", seed=0).readings))[0]
    with pytest.raises(ValueError):
        agent.investigate(power)
