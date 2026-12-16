from dataclasses import replace
from datetime import timedelta

import pytest

from detector.detector import detect
from simulator.scenarios import (DEFAULT_START, SCENARIOS, run_normal, run_scenario)

SEEDS = [0, 1, 2, 3, 4]          # for the 24 h normal-day check
SCENARIO_SEEDS = [0, 1, 2]       # 103 scenarios x seeds: keep the suite quick


# ---------- no false alarms ----------

@pytest.mark.parametrize("seed", SEEDS)
def test_24h_of_normal_data_raises_no_alerts(seed):
    run = run_normal(seed=seed, duration_s=24 * 3600)
    assert detect(run.readings) == []


# ---------- every injected fault is caught ----------

@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS))
@pytest.mark.parametrize("seed", SCENARIO_SEEDS)
def test_every_scenario_raises_an_alert_on_the_right_sensors(scenario_id, seed):
    run = run_scenario(scenario_id, seed=seed)
    alerts = detect(run.readings)
    assert alerts, f"{scenario_id} raised no alert"
    # nothing before the fault, and nothing on sensors that were not broken
    assert all(a.raised_at >= run.truth.fault_start for a in alerts)
    assert {a.sensor_id for a in alerts} <= set(run.truth.sensors_affected)


@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS))
def test_alert_comes_soon_after_the_fault(scenario_id):
    run = run_scenario(scenario_id, seed=0)
    first = min(a.raised_at for a in detect(run.readings))
    assert first - run.truth.fault_start <= timedelta(minutes=20)


def test_water_blockage_alerts_show_the_pressure_pattern():
    run = run_scenario("WTR-01", seed=0)
    alerts = detect(run.readings)
    by_sensor = {a.sensor_id: a.rule for a in alerts}
    assert by_sensor["WTR-L3-P3"] in ("low", "rate")
    assert by_sensor["WTR-L3-FLOW"] in ("low", "rate")
    assert all(a.system == "water" for a in alerts)


def test_stuck_sensor_is_reported_as_flatline():
    alerts = detect(run_scenario("MON-02", seed=0).readings)
    assert [a.rule for a in alerts] == ["flatline"]


# ---------- persistence: short blips are ignored ----------

def _bump_one_sensor(run, sensor_id, delta, n_readings):
    """Return readings where `sensor_id` is shifted by `delta` for n_readings in a row."""
    hit, out = 0, []
    cut = run.truth.fault_start if run.truth else DEFAULT_START + timedelta(hours=1)
    for r in run.readings:
        if r.sensor_id == sensor_id and r.timestamp >= cut and hit < n_readings:
            r = replace(r, value=r.value + delta)
            hit += 1
        out.append(r)
    return out


def test_a_single_bad_reading_raises_nothing():
    run = run_normal(seed=0)
    assert detect(_bump_one_sensor(run, "PWR-FEEDER2-KW", 150, 1)) == []
    assert detect(_bump_one_sensor(run, "TMP-OVEN-Z2", 50, 1)) == []
    assert detect(_bump_one_sensor(run, "WTR-L3-P3", -3.0, 1)) == []


def test_a_very_short_fault_is_ignored_by_persistence():
    run = run_normal(seed=0)
    # a +8 C blip (188 C: under the 190 C hard limit) of only 2 readings (20 s) is shorter than the early-warning
    # rule's persistence (30 s), so it raises nothing
    assert detect(_bump_one_sensor(run, "TMP-OVEN-Z2", 8, 2)) == []


def test_a_fault_that_lasts_long_enough_does_alert():
    run = run_normal(seed=0)
    alerts = detect(_bump_one_sensor(run, "TMP-OVEN-Z2", 20, 30))   # 5 minutes
    assert {a.rule for a in alerts} == {"rise", "high"}              # early warning first, then the limit
    assert {a.severity for a in alerts} == {"critical"}


# ---------- the Alert object ----------

def test_alert_has_what_the_router_needs():
    alert = detect(run_scenario("PWR-01", seed=0).readings)[0]
    assert alert.system == "electricity"
    assert alert.sensor_id == "PWR-FEEDER2-KW"
    assert alert.started_at <= alert.raised_at
    d = alert.to_dict()
    assert d["system"] == "electricity" and isinstance(d["raised_at"], str)


def test_one_ongoing_problem_raises_one_alert_not_hundreds():
    alerts = detect(run_scenario("PWR-01", seed=0).readings)
    assert len([a for a in alerts if a.rule == "high"]) == 1
