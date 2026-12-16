"""The plant table (simulator/plant.py), the new detector rule kinds and the new agents."""
from datetime import datetime, timedelta

import pytest

from agents.data_source import ListDataSource
from agents.llm import FakeLLM
from agents.router import build_router
from detector.detector import Detector, detect
from detector.rules import Rule, default_rules
from simulator.catalogue import load_catalogue
from simulator.factory import build_factory
from simulator.models import Reading
from simulator.plant import CROSS, SPECS
from simulator.scenarios import SCENARIOS, run_normal, run_scenario
from tests.fakes import diagnose_generic


def test_every_catalogue_scenario_is_now_simulated():
    assert {c.id for c in load_catalogue()} == set(SCENARIOS)


def test_plant_table_is_consistent():
    ids = [s.id for s in SPECS]
    assert len(ids) == len(set(ids))
    sensors = [s.sensor_id for s in build_factory()]
    assert len(sensors) == len(set(sensors)), "duplicate sensor ids"
    rule_sensors = {r.sensor_id for r in default_rules()}
    assert rule_sensors <= set(sensors)
    assert {s.sensor for s in SPECS} <= rule_sensors          # every scenario sensor has a rule
    for s in SPECS:
        assert s.word in s.causes.lower(), f"{s.id}: runbook causes must contain {s.word!r}"
        assert len(s.steps.split("|")) >= 3
    assert set(CROSS) == {"XSY-02", "XSY-03", "XSY-04", "XSY-05"}


def test_a_status_sensor_has_no_noise():
    status = [s for s in build_factory() if s.unit == "state"]
    assert status and all(s.noise == 0 for s in status)


@pytest.mark.parametrize("seed", [0, 1])
def test_a_normal_day_is_quiet_for_the_whole_plant(seed):
    assert detect(run_normal(seed=seed, duration_s=6 * 3600).readings) == []


# ---------- new rule kinds ----------

def _reading(ts, sid, value, system="monitoring"):
    return Reading(ts, sid, system, "Somewhere", "thing", "u", value)


def test_nodata_rule_fires_when_a_sensor_goes_quiet_and_rearms_when_it_returns():
    d = Detector([Rule("A", "nodata", window_s=60, persist_s=0), Rule("B", "high", 100.0)])
    t0 = datetime(2026, 1, 1)
    alerts = []
    for i in range(30):                     # A speaks for 100 s, then goes silent; B keeps going
        ts = t0 + timedelta(seconds=10 * i)
        group = [_reading(ts, "B", 1.0)] + ([_reading(ts, "A", 1.0)] if i < 10 else [])
        alerts += d.update(ts, group)
    assert [a.rule for a in alerts] == ["nodata"] and alerts[0].sensor_id == "A"
    assert alerts[0].started_at == t0 + timedelta(seconds=90)      # when the last reading arrived
    again = d.update(t0 + timedelta(seconds=300), [_reading(t0 + timedelta(seconds=300), "A", 1.0)])
    assert again == []                       # back again: re-armed, nothing to say


def test_nodata_rule_ignores_a_sensor_that_never_reported():
    d = Detector([Rule("GHOST", "nodata", window_s=30, persist_s=0)])
    t0 = datetime(2026, 1, 1)
    assert all(d.update(t0 + timedelta(seconds=10 * i), [_reading(t0 + timedelta(seconds=10 * i), "X", 1.0)]) == []
               for i in range(20))


def test_diff_rule_fires_only_when_twin_sensors_disagree():
    rule = Rule("TWIN", "diff", 8.0, persist_s=20, other="MAIN")
    d = Detector([rule])
    t0 = datetime(2026, 1, 1)
    out = []
    for i in range(20):
        ts = t0 + timedelta(seconds=10 * i)
        twin = 100.0 if i < 10 else 115.0
        out += d.update(ts, [_reading(ts, "MAIN", 100.0), _reading(ts, "TWIN", twin)])
    assert [a.rule for a in out] == ["diff"] and out[0].sensor_id == "TWIN"


def test_dropout_fault_removes_readings():
    run = run_scenario("MON-01", seed=0)
    sid = "MON-TX9-LEVEL"
    times = [r.timestamp for r in run.readings if r.sensor_id == sid]
    assert max(times) < run.truth.fault_start
    assert any(r.timestamp > run.truth.fault_start for r in run.readings)      # others carry on


# ---------- the sensor agent describes the new shapes ----------

def _report(scenario):
    run = run_scenario(scenario, seed=0)
    llm = FakeLLM(diagnose_generic)
    reports = build_router(llm, ListDataSource(run.readings)).handle(detect(run.readings))
    return reports, llm.prompts


def test_a_step_without_a_rate_rule_is_described_as_sudden():
    _, prompts = _report("AIR-01")                      # the header pressure drops in one step
    assert "shape: sudden" in prompts[0]


def test_a_slow_drift_is_described_as_gradual():
    _, prompts = _report("TMP-05")
    assert "shape: gradual" in prompts[0]


def test_a_silent_sensor_is_described_as_silent():
    _, prompts = _report("MON-01")
    assert "shape: silent" in prompts[0] and "no readings" in prompts[0]


def test_water_pumps_use_the_general_agent_and_line_3_still_uses_the_pressure_agent():
    pump, _ = _report("WTR-06")
    line, _ = _report("WTR-01")
    assert "Pressure pattern" not in pump[0].evidence and pump[0].location == "Pump 3 - motor"
    assert "Pattern: blockage" in line[0].evidence


@pytest.mark.parametrize("scenario,system", [("AIR-01", "utilities"), ("GAS-01", "safety"),
                                              ("EFF-01", "effluent")])
def test_utilities_safety_and_effluent_incidents_get_their_own_agent(scenario, system):
    reports, _ = _report(scenario)
    assert [r.system for r in reports] == [system] and reports[0].llm_ok


# ---------- cross-system patterns ----------

@pytest.mark.parametrize("scenario,systems", [("XSY-02", {"temperature", "machinery"}),
                                               ("XSY-03", {"utilities", "machinery"}),
                                               ("XSY-04", {"water", "quality"})])
def test_a_known_cause_then_effect_becomes_one_cross_system_incident(scenario, systems):
    run = run_scenario(scenario, seed=0)
    alerts = detect(run.readings)
    assert {a.system for a in alerts} == systems
    reports = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings)).handle(alerts)
    assert len(reports) == 1 and reports[0].system == "cross-system"


def test_the_effect_alone_is_not_called_cross_system():
    from simulator.plant import by_id
    run = run_scenario("MCH-02", seed=0)
    reports = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings)).handle(detect(run.readings))
    assert [r.system for r in reports] == ["machinery"]
    assert by_id()["MCH-02"].sensor in {a.sensor_id for a in detect(run.readings)}


def test_the_effect_long_before_the_cause_is_not_linked():
    from agents.correlation import link_patterns
    from agents.incident import group_alerts
    run = run_scenario("XSY-02", seed=0)
    incidents = group_alerts(detect(run.readings))
    assert [i.system for i in link_patterns(incidents)] == ["cross-system"]
    from agents.correlation import PATTERNS, Pattern
    import agents.correlation as c
    c.PATTERNS = (Pattern("x", PATTERNS[0].cause, PATTERNS[0].effect, gap_s=10),)
    try:
        assert sorted(i.system for i in link_patterns(incidents)) == ["machinery", "temperature"]
    finally:
        c.PATTERNS = PATTERNS
