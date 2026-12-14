import pytest

from agents.data_source import ListDataSource
from agents.incident import group_alerts
from agents.llm import FakeLLM
from agents.router import RUNBOOK_ROOT, Router, build_router
from agents.rag import RunbookStore
from agents.sensor_agent import SensorAgent
from detector.detector import detect
from simulator.scenarios import SCENARIOS, run_normal, run_scenario
from tests.fakes import diagnose_generic

SEEDS = [0, 1, 2, 3, 4]

# scenario -> (runbook the agent should pick first, a word the root cause must contain)
EXPECTED = {
    "WTR-01": ("Water line blockage or closed valve", "strainer"),
    "PWR-01": ("Power spike on a feeder", "load"),
    "TMP-01": ("Oven zone overheating", "thermocouple"),
    "MCH-08": ("Bearing wear (vibration trend)", "bearing"),
    "MON-02": ("Stuck (frozen) sensor", "sensor"),
}


def pipeline(run, llm=None):
    llm = llm or FakeLLM(diagnose_generic)
    router = build_router(llm, ListDataSource(run.readings))
    return router.handle(detect(run.readings)), llm


def test_expected_table_covers_every_scenario():
    assert set(EXPECTED) == set(SCENARIOS)


# ---------- the whole chain: sensors -> detector -> router -> agent -> report ----------

@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS))
def test_every_scenario_gives_one_correct_report(scenario_id, seed):
    run = run_scenario(scenario_id, seed=seed)
    reports, _ = pipeline(run)
    assert len(reports) == 1, [r.problem for r in reports]
    report = reports[0]
    runbook, cause_word = EXPECTED[scenario_id]
    assert report.system == run.truth.system
    assert report.location == run.truth.location
    assert report.runbooks_used[0] == runbook
    assert cause_word in report.root_cause.lower()
    assert report.llm_ok and report.needs_approval


@pytest.mark.parametrize("seed", SEEDS)
def test_normal_day_gives_no_reports(seed):
    reports, llm = pipeline(run_normal(seed=seed, duration_s=6 * 3600))
    assert reports == [] and llm.prompts == []      # no alert, so the LLM is never even called


# ---------- routing ----------

def test_frozen_oven_sensor_goes_to_monitoring_not_temperature():
    alerts = detect(run_scenario("MON-02", seed=0).readings)
    assert {a.system for a in alerts} == {"temperature"}      # the sensor measures temperature...
    assert [i.system for i in group_alerts(alerts)] == ["monitoring"]   # ...but it is an instrument problem


def test_two_problems_at_once_give_two_reports_for_the_right_agents():
    water = run_scenario("WTR-01", seed=0)
    power = run_scenario("PWR-01", seed=0)
    merged = ([r for r in water.readings if r.system == "water"]
              + [r for r in power.readings if r.system != "water"])
    router = build_router(FakeLLM(diagnose_generic), ListDataSource(merged))
    reports = router.handle(detect(merged))
    assert sorted(r.system for r in reports) == ["electricity", "water"]
    by = {r.system: r for r in reports}
    assert by["water"].location == water.truth.location
    assert by["electricity"].location == power.truth.location


def test_each_agent_only_sees_its_own_runbooks():
    run = run_scenario("PWR-01", seed=0)
    _, llm = pipeline(run)
    assert "Runbook: Power spike on a feeder" in llm.prompts[0]
    assert "Runbook: Water line" not in llm.prompts[0]


def test_agent_gets_facts_but_no_answer_key():
    run = run_scenario("TMP-01", seed=0)
    _, llm = pipeline(run)
    facts = llm.prompts[0].split("RUNBOOKS")[0]
    assert "typical 180" in facts and "shape: gradual" in facts and "still abnormal" in facts
    assert "TMP-01" not in facts and run.truth.root_cause not in facts


def test_power_spike_is_described_as_sudden_and_recovered():
    _, llm = pipeline(run_scenario("PWR-01", seed=0))
    facts = llm.prompts[0].split("RUNBOOKS")[0]
    assert "shape: sudden" in facts and "back to normal" in facts


def test_search_picks_the_right_runbook_among_two_per_system():
    # sudden vibration jump should pick the other machinery runbook than a slow trend
    store = RunbookStore.from_folder(RUNBOOK_ROOT / "machinery")
    assert store.retrieve("machinery vibration high above sudden jump spike", k=1)[0].title == "Sudden vibration jump"
    assert store.retrieve("machinery vibration high above gradual drift trend slowly rising", k=1)[0].title \
        == "Bearing wear (vibration trend)"
    cold = RunbookStore.from_folder(RUNBOOK_ROOT / "temperature")
    assert cold.retrieve("temperature low below falling", k=1)[0].title == "Oven zone too cold"


# ---------- when things go wrong, the router keeps going ----------

def test_system_without_an_agent_gives_a_flagged_report_and_other_incidents_continue():
    water = run_scenario("WTR-01", seed=0)
    power = run_scenario("PWR-01", seed=0)
    merged = ([r for r in water.readings if r.system == "water"]
              + [r for r in power.readings if r.system != "water"])
    full = build_router(FakeLLM(diagnose_generic), ListDataSource(merged))
    router = Router({"water": full.agents["water"]})          # no electricity agent
    reports = {r.system: r for r in router.handle(detect(merged))}
    assert reports["water"].llm_ok
    assert not reports["electricity"].llm_ok
    assert "No agent available" in reports["electricity"].problem
    assert reports["electricity"].location == "Feeder 2 (body shop)"


def test_a_crashing_agent_does_not_stop_the_router():
    run = run_scenario("PWR-01", seed=0)
    def boom(prompt): raise RuntimeError("LLM service down")
    reports, _ = pipeline(run, FakeLLM(boom))
    assert len(reports) == 1 and not reports[0].llm_ok
    assert "RuntimeError" in reports[0].problem and reports[0].needs_approval


def test_sensor_agent_refuses_the_wrong_system():
    run = run_scenario("WTR-01", seed=0)
    agent = SensorAgent("electricity", "x", FakeLLM("{}"), ListDataSource(run.readings),
                        RunbookStore.from_folder(RUNBOOK_ROOT / "electricity"))
    with pytest.raises(ValueError):
        agent.investigate(group_alerts(detect(run.readings))[0])
