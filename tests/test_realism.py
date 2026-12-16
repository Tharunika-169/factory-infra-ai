"""Realistic roughness (coloured noise, one-sample glitches, quantisation) must not cause
false alarms and must not hide real faults."""
import statistics

import pytest

from detector.detector import detect
from simulator.factory import build_factory
from simulator.realism import roughen
from simulator.scenarios import SCENARIOS, run_normal, run_scenario


def _rough(run, seed=0, **kw):
    return roughen(run.readings, build_factory(), seed=seed, **kw)


def test_roughening_changes_values_but_not_status_signals():
    run = run_normal(seed=0, duration_s=1800)
    rough = _rough(run)
    assert len(rough) == len(run.readings)
    assert any(a.value != b.value for a, b in zip(run.readings, rough))
    status = {s.sensor_id for s in build_factory() if s.noise == 0}
    assert all(a.value == b.value for a, b in zip(run.readings, rough) if a.sensor_id in status)


def test_roughening_is_reproducible():
    run = run_normal(seed=0, duration_s=1800)
    assert _rough(run, seed=3) == _rough(run, seed=3)
    assert _rough(run, seed=3) != _rough(run, seed=4)


def test_noise_is_coloured_neighbouring_errors_are_related():
    run = run_normal(seed=0, duration_s=6 * 3600)
    base = {(r.timestamp, r.sensor_id): r.value for r in run.readings}
    sensor = next(s.sensor_id for s in build_factory() if s.noise > 0)
    diffs = [r.value - base[(r.timestamp, r.sensor_id)] for r in _rough(run, glitch_rate=0.0) if r.sensor_id == sensor]
    mean = statistics.fmean(diffs)
    num = sum((a - mean) * (b - mean) for a, b in zip(diffs, diffs[1:]))
    den = sum((a - mean) ** 2 for a in diffs)
    assert num / den > 0.5


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_a_realistic_normal_day_is_still_quiet(seed):
    assert detect(_rough(run_normal(seed=seed, duration_s=6 * 3600), seed=seed)) == []


def test_single_glitches_are_ignored_by_persistence():
    run = run_normal(seed=0, duration_s=6 * 3600)
    rough = _rough(run, glitch_rate=0.01)             # 20x more glitches than normal
    base = {(r.timestamp, r.sensor_id): r.value for r in run.readings}
    assert sum(abs(r.value - base[(r.timestamp, r.sensor_id)]) > 0 for r in rough) > 1000
    assert detect(rough) == []


SAMPLE = ["WTR-01", "WTR-03", "PWR-01", "TMP-01", "MCH-01", "MCH-08", "UTL-01", "SAF-01", "EFL-01"]


@pytest.mark.parametrize("scenario", [s for s in SAMPLE if s in SCENARIOS])
def test_faults_are_still_caught_on_realistic_data(scenario):
    run = run_scenario(scenario)
    alerts = detect(_rough(run))
    assert alerts, scenario
    assert min(a.started_at for a in alerts) >= run.truth.fault_start


def test_a_frozen_sensor_stays_frozen_after_roughening():
    """Roughness must not un-freeze a stuck sensor (a stuck sensor repeats one number, it gets no new noise)."""
    run = run_scenario("MON-02")
    rough = _rough(run)
    sensor = run.truth.sensors_affected[0]
    frozen = [r.value for r in rough if r.sensor_id == sensor and r.timestamp >= run.truth.fault_start]
    assert len(set(frozen)) == 1
    assert any(a.rule == "flatline" for a in detect(rough))
