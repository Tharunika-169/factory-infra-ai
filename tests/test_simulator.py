import statistics
from datetime import timedelta

import pytest

from simulator.factory import build_factory
from simulator.player import replay
from simulator.scenarios import (DEFAULT_FAULT_START_S, DEFAULT_START, SCENARIOS,
                                 run_normal, run_scenario)


def series(run, sensor_id):
    return [r for r in run.readings if r.sensor_id == sensor_id]


def before_after(run, sensor_id):
    rows = series(run, sensor_id)
    cut = DEFAULT_START + timedelta(seconds=DEFAULT_FAULT_START_S)
    return ([r.value for r in rows if r.timestamp < cut],
            [r.value for r in rows if r.timestamp >= cut])


# ---------- normal data ----------

def test_same_seed_gives_identical_data():
    assert run_normal(seed=1).readings == run_normal(seed=1).readings


def test_different_seed_gives_different_data():
    assert run_normal(seed=1).readings != run_normal(seed=2).readings


def test_reading_count_is_sensors_times_steps():
    run = run_normal()
    assert len(run.readings) == len(build_factory()) * (7200 // 10)
    assert run.truth is None


def test_normal_values_stay_near_their_base():
    run = run_normal()
    for spec in build_factory():
        values = [r.value for r in series(run, spec.sensor_id)]
        mean = statistics.mean(values)
        assert abs(mean - spec.base) <= 0.1 * abs(spec.base), spec.sensor_id
        assert max(values) <= spec.base + 7 * spec.noise + abs(spec.base) * spec.daily_amplitude, spec.sensor_id


def test_readings_are_in_time_order():
    stamps = [r.timestamp for r in run_normal().readings]
    assert stamps == sorted(stamps)


# ---------- fault injection ----------

def test_data_before_the_fault_matches_a_normal_run():
    normal = run_normal(seed=5)
    for sid in SCENARIOS:
        faulty = run_scenario(sid, seed=5)
        cut = DEFAULT_START + timedelta(seconds=DEFAULT_FAULT_START_S)
        assert ([r for r in faulty.readings if r.timestamp < cut]
                == [r for r in normal.readings if r.timestamp < cut]), sid


def test_water_blockage_stops_flow_and_shows_where():
    run = run_scenario("WTR-01")
    flow_before, flow_after = before_after(run, "WTR-L3-FLOW")
    assert statistics.mean(flow_before) > 35
    assert max(flow_after) < 2
    p = {s: before_after(run, s) for s in ("WTR-L3-P1", "WTR-L3-P2", "WTR-L3-P3", "WTR-L3-P4")}
    # upstream of the blockage pressure rises, downstream it collapses
    assert statistics.mean(p["WTR-L3-P1"][1]) > statistics.mean(p["WTR-L3-P1"][0]) + 0.4
    assert statistics.mean(p["WTR-L3-P2"][1]) > statistics.mean(p["WTR-L3-P2"][0]) + 0.4
    assert max(p["WTR-L3-P3"][1]) < 0.5
    assert max(p["WTR-L3-P4"][1]) < 0.5


def test_power_spike_rises_then_returns():
    run = run_scenario("PWR-01")
    rows = series(run, "PWR-FEEDER2-KW")
    start = DEFAULT_START + timedelta(seconds=DEFAULT_FAULT_START_S)
    during = [r.value for r in rows if start + timedelta(minutes=2) < r.timestamp < start + timedelta(minutes=18)]
    after = [r.value for r in rows if r.timestamp > start + timedelta(minutes=25)]
    assert statistics.mean(during) > 250
    assert statistics.mean(after) < 200


def test_oven_drifts_up_gradually():
    run = run_scenario("TMP-01")
    rows = series(run, "TMP-OVEN-Z2")
    start = DEFAULT_START + timedelta(seconds=DEFAULT_FAULT_START_S)
    at = lambda minutes: next(r.value for r in rows if r.timestamp >= start + timedelta(minutes=minutes))
    assert at(2) < at(5) < at(9)          # gradual, not a jump
    assert at(15) > 215                   # settles ~40 C higher


def test_bearing_vibration_trends_upward():
    run = run_scenario("MCH-08")
    _, after = before_after(run, "MCH-PRESS1-VIB")
    assert statistics.mean(after[-30:]) > statistics.mean(after[:30]) + 3


def test_stuck_sensor_flatlines_exactly():
    run = run_scenario("MON-02")
    before, after = before_after(run, "TMP-OVEN-Z1")
    assert statistics.pstdev(before) > 0.3      # alive before
    assert len(set(after)) == 1                 # frozen after


def test_other_sensors_are_unaffected_by_a_fault():
    normal, faulty = run_normal(seed=2), run_scenario("WTR-01", seed=2)
    assert series(normal, "PWR-FEEDER2-KW") == series(faulty, "PWR-FEEDER2-KW")


# ---------- ground truth ----------

def test_ground_truth_describes_the_fault():
    t = run_scenario("WTR-01").truth
    assert t.scenario_id == "WTR-01"
    assert t.system == "water"
    assert "between P2 and P3" in t.location
    assert t.fault_start == DEFAULT_START + timedelta(seconds=DEFAULT_FAULT_START_S)
    assert set(t.sensors_affected) == {"WTR-L3-FLOW", "WTR-L3-P1", "WTR-L3-P2", "WTR-L3-P3", "WTR-L3-P4"}


def test_every_scenario_has_truth_and_changes_its_sensors():
    normal = run_normal()
    for sid in SCENARIOS:
        run = run_scenario(sid)
        assert run.truth and run.truth.scenario_id == sid
        for sensor in run.truth.sensors_affected:
            assert series(run, sensor) != series(normal, sensor), (sid, sensor)


def test_unknown_scenario_is_rejected():
    with pytest.raises(ValueError):
        run_scenario("NOPE-99")


# ---------- player ----------

def test_replay_yields_one_group_per_timestamp_in_order():
    run = run_normal()
    groups = list(replay(run.readings))
    assert len(groups) == 7200 // 10
    assert all(len(g) == len(build_factory()) for _, g in groups)
    stamps = [ts for ts, _ in groups]
    assert stamps == sorted(stamps)
