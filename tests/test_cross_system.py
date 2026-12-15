from datetime import timedelta

import pytest

from agents.correlation import correlate
from agents.data_source import ListDataSource
from agents.dispatcher import Dispatcher
from agents.incident import Incident, asset_of, group_alerts
from agents.llm import FakeLLM
from agents.pipeline import run_live
from agents.router import Router, build_router
from agents.runner import PriorityRunner
from detector.detector import Detector, detect
from simulator.scenarios import run_normal, run_scenario
from tests.fakes import diagnose_generic
from tests.test_dispatcher import StubAgent, alert, at


def loc_alert(ts, system, location, sensor="S1", **kw):
    a = alert(ts, system, sensor=sensor, **kw)
    return type(a)(**{**a.__dict__, "location": location})


# ---------- two problems in the same system ----------

def test_asset_is_the_part_of_the_location_before_the_dash():
    assert asset_of(loc_alert(at(0), "water", "Line 3 - P2")) == "Line 3"
    assert asset_of(loc_alert(at(0), "water", "Feeder 2 (body shop)")) == "Feeder 2 (body shop)"


def test_two_water_lines_are_two_incidents_but_one_line_stays_one():
    alerts = [loc_alert(at(0), "water", "Line 3 - P2", "A"), loc_alert(at(5), "water", "Line 3 - P3", "B"),
              loc_alert(at(10), "water", "Line 5 - P1", "C")]
    incidents = group_alerts(alerts)
    assert sorted((i.asset, len(i.alerts)) for i in incidents) == [("Line 3", 2), ("Line 5", 1)]


def test_dispatcher_runs_one_agent_per_asset():
    agents = {"water": StubAgent("water")}
    d = Dispatcher(Router(agents))
    d.feed(at(0), [loc_alert(at(0), "water", "Line 3 - P2", "A"), loc_alert(at(0), "water", "Line 5 - P1", "C")])
    d.tick(at(180))
    assert sorted(i.asset for i in agents["water"].seen) == ["Line 3", "Line 5"]


# ---------- the correlator ----------

def inc(system, t, n=1):
    return Incident(f"I-{system}", system, tuple(alert(at(t), system, sensor=f"{system}{i}") for i in range(n)))


def test_three_systems_with_power_become_one_cross_system_incident():
    out = correlate([inc("electricity", 0), inc("water", 20), inc("temperature", 170)])
    assert [i.system for i in out] == ["cross-system"] and len(out[0].alerts) == 3


def test_without_a_power_event_nothing_is_merged():
    assert len(correlate([inc("water", 0), inc("temperature", 10), inc("machinery", 20)])) == 3


def test_two_systems_are_not_enough():
    assert len(correlate([inc("electricity", 0), inc("water", 20)])) == 2


def test_systems_too_far_apart_in_time_are_not_merged():
    assert len(correlate([inc("electricity", 0), inc("water", 20), inc("temperature", 5000)])) == 3


def test_a_frozen_sensor_incident_is_not_counted_as_a_system():
    assert len(correlate([inc("electricity", 0), inc("water", 20), inc("monitoring", 30)])) == 3


def test_unrelated_incidents_stay_separate_next_to_the_cross_system_one():
    out = correlate([inc("electricity", 0), inc("water", 20), inc("temperature", 30), inc("machinery", 9000)])
    assert sorted(i.system for i in out) == ["cross-system", "machinery"]


# ---------- the scenarios ----------

def test_power_failure_is_one_report_and_names_power_as_the_earliest_event():
    run = run_scenario("XSY-01", seed=0)
    reports = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings)).handle(detect(run.readings))
    assert len(reports) == 1 and reports[0].system == "cross-system"
    assert reports[0].location == run.truth.location
    ev = reports[0].evidence
    assert "alarms in 3 systems" in ev and "Earliest event: electricity" in ev and "Power event present: yes" in ev


def test_without_correlation_the_same_data_would_be_three_incidents():
    run = run_scenario("XSY-01", seed=0)
    assert sorted(i.system for i in group_alerts(detect(run.readings))) == ["electricity", "temperature", "water"]


def test_outage_alone_is_critical_and_reported_immediately():
    run = run_scenario("PWR-03", seed=0)
    router = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings))
    out = run_live(run.readings, Detector(), Dispatcher(router))
    assert [d.reason for d in out] == ["critical"]


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_live_power_failure_gives_an_immediate_power_report_then_one_cross_system_report(seed):
    run = run_scenario("XSY-01", seed=seed)
    router = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings))
    out = run_live(run.readings, Detector(), Dispatcher(router))
    assert [d.reason for d in out] == ["critical", "cross-system"]
    assert out[0].report.system == "electricity" and out[1].report.system == "cross-system"
    assert out[1].report.location == run.truth.location
    # the water and oven incidents were folded into the cross-system one, not sent on their own
    assert {d.report.system for d in out} == {"electricity", "cross-system"}


def test_live_with_parallel_runner_gives_the_same_result():
    run = run_scenario("XSY-01", seed=0)
    router = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings))
    with PriorityRunner(workers=3) as runner:
        out = run_live(run.readings, Detector(), Dispatcher(router, runner=runner))
        assert [d.reason for d in out] == ["critical", "cross-system"]
        assert out[1].report.system == "cross-system"


def test_two_systems_with_power_are_still_reported_separately_live():
    # water + power only: below the 3-system threshold, so each gets its own report
    water, power = run_scenario("WTR-01", seed=0), run_scenario("PWR-01", seed=0)
    merged = ([r for r in water.readings if r.system == "water"] + [r for r in power.readings if r.system != "water"])
    merged.sort(key=lambda r: (r.timestamp, r.sensor_id))
    router = build_router(FakeLLM(diagnose_generic), ListDataSource(merged))
    out = run_live(merged, Detector(), Dispatcher(router))
    assert {"water", "electricity"} <= {d.report.system for d in out} and "cross-system" not in {d.report.system for d in out}


def test_normal_day_still_gives_nothing():
    run = run_normal(seed=0, duration_s=6 * 3600)
    router = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings))
    assert run_live(run.readings, Detector(), Dispatcher(router)) == []
