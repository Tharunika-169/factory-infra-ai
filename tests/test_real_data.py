"""Calibration from data, learned bands, gated rules, runbook signatures, and (when the public
datasets are downloaded) checks on REAL data. Real-data tests skip if data/real/ is empty."""
import math
import random
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from agents.rag import RunbookStore
from detector.calibrate import auto_calibrate, band_rules, flat_rules, quantile_rules, rate_rule, robust_center_spread
from detector.config import rules_from_json, rules_to_json
from detector.detector import Detector, detect
from detector.rules import Rule
from simulator import realdata as rd
from simulator.models import Reading

T0 = datetime(2026, 1, 5)


def series(fn, n, step_s=60, sensor="S"):
    return [Reading(T0 + timedelta(seconds=i * step_s), sensor, "x", "Here", "thing", "u", fn(i)) for i in range(n)]


def test_robust_spread_ignores_a_few_spikes():
    values = [10.0 + 0.1 * math.sin(i) for i in range(1000)] + [500.0] * 5
    center, spread = robust_center_spread(values)
    assert center == pytest.approx(10.0, abs=0.1) and spread < 0.2


def test_flat_limits_surround_normal_and_catch_a_fault():
    rng = random.Random(1)
    healthy = series(lambda i: 50 + rng.gauss(0, 0.5), 2000)
    rules = flat_rules("S", [r.value for r in healthy], k=6)
    assert detect(healthy, rules) == []
    faulty = series(lambda i: 50 + rng.gauss(0, 0.5) + (8 if i > 100 else 0), 300)
    assert detect(faulty, rules)


def test_bands_follow_a_daily_rhythm_that_flat_limits_cannot():
    rng = random.Random(2)
    day = lambda i: 20 + 10 * math.sin(2 * math.pi * ((i * 60) % 86400) / 86400) + rng.gauss(0, 0.3)
    history = series(day, 24 * 60 * 14)
    pairs = [(r.timestamp, r.value) for r in history]
    bands = band_rules("S", pairs, k=3)
    flat = flat_rules("S", [v for _, v in pairs], k=6)
    # a fault that is normal for the afternoon but abnormal at night: +8 at 03:00
    test = series(lambda i: day(i) + (8 if 2 * 60 < (i % 1440) < 5 * 60 else 0), 24 * 60 * 3)
    assert len(detect(test, bands)) >= 3          # once per night
    assert detect(test, flat) == []               # the flat limits are too wide to see it


def test_band_rule_survives_json_and_is_validated():
    rules = band_rules("S", [(T0 + timedelta(hours=i), 1.0 + (i % 24) * 0.1) for i in range(24 * 30)], k=4)
    assert rules_from_json(rules_to_json(rules)) == rules
    with pytest.raises(ValueError):
        rules_from_json([{"sensor_id": "S", "kind": "band", "bands": [[0, 1]] * 5}])
    with pytest.raises(ValueError):
        rules_from_json([{"sensor_id": "S", "kind": "band", "bands": [[2, 1]] * 24}])


def test_quantile_rule_for_a_lopsided_signal():
    rng = random.Random(3)
    load = [rng.expovariate(1.0) for _ in range(5000)]            # mostly small, sometimes big
    rule = quantile_rules("S", load, q=0.999, margin=1.1)[0]
    assert rule.limit > sorted(load)[int(0.999 * len(load))]


def test_rate_rule_is_larger_than_normal_steps():
    rng = random.Random(4)
    values = [100 + rng.gauss(0, 1) for _ in range(3000)]
    assert rate_rule("S", values).limit > 4


def test_auto_calibrate_picks_a_rule_that_is_quiet_on_held_back_data():
    rng = random.Random(5)
    history = series(lambda i: 5 + rng.gauss(0, 0.2), 6000)
    rules, chosen = auto_calibrate("S", history)
    assert rules and chosen
    later = series(lambda i: 5 + rng.gauss(0, 0.2), 3000)
    later = [replace(r, timestamp=r.timestamp + timedelta(days=30)) for r in later]
    assert len(detect(later, rules)) <= 2


def test_gated_rule_only_applies_while_the_other_sensor_says_so():
    gated = Rule("CUR", "low", 5.0, persist_s=0, gate="CMD>0.5")
    d = Detector([gated])
    out = []
    for i in range(10):                                   # pump NOT commanded: current 0 is fine
        ts = T0 + timedelta(seconds=10 * i)
        out += d.update(ts, [Reading(ts, "CMD", "x", "L", "m", "u", 0.0), Reading(ts, "CUR", "x", "L", "m", "u", 0.0)])
    assert out == []
    ts = T0 + timedelta(seconds=200)                      # commanded ON, current still 0: alarm
    out = d.update(ts, [Reading(ts, "CMD", "x", "L", "m", "u", 1.0), Reading(ts, "CUR", "x", "L", "m", "u", 0.0)])
    assert [a.sensor_id for a in out] == ["CUR"]


def test_a_bad_gate_is_refused():
    with pytest.raises(ValueError):
        rules_from_json([{"sensor_id": "A", "kind": "low", "limit": 1, "gate": "nonsense"}])


def test_runbook_signature_breaks_a_tie_between_similar_runbooks(tmp_path):
    (tmp_path / "a.md").write_text("# Cooler\nSignature: S1 S2 S3\nSymptoms: pressure low below.\n")
    (tmp_path / "b.md").write_text("# Valve\nSignature: S2\nSymptoms: pressure low below.\n")
    store = RunbookStore.from_folder(tmp_path)
    assert store.retrieve("pressure low below", k=1, sensors=("S2",))[0].title == "Valve"
    assert store.retrieve("pressure low below", k=1, sensors=("S1", "S2", "S3"))[0].title == "Cooler"
    assert store.retrieve("pressure low below", k=1)                           # no sensors: still finds one


# ---------- real data (skipped when not downloaded) ----------

needs_power = pytest.mark.skipif(not rd.available("power"), reason="run: python -m scripts.fetch_real_data")
needs_hyd = pytest.mark.skipif(not rd.available("hydraulic"), reason="run: python -m scripts.fetch_real_data")


@needs_power
def test_real_mains_voltage_limits_learned_on_h1_are_quiet_in_h2():
    readings = rd.load_power("2007-01-01", "2008-01-01", every_min=1)
    volts = [r for r in readings if r.sensor_id == "REAL-PWR-V"]
    train = [r.value for r in volts if r.timestamp < datetime(2007, 7, 1)]
    test = [r for r in volts if r.timestamp >= datetime(2007, 7, 1)]
    assert len(train) > 100_000 and len(test) > 100_000
    assert len(detect(test, flat_rules("REAL-PWR-V", train, k=6))) <= 2


@needs_power
def test_real_data_has_real_gaps_that_the_feed_handles():
    from agents.feed import FeedParser
    readings = rd.load_power("2007-01-01", "2007-02-01")
    times = sorted({r.timestamp for r in readings})
    gaps = [b - a for a, b in zip(times, times[1:]) if b - a > timedelta(minutes=1)]
    assert gaps, "the real data should contain missing minutes"
    parser = FeedParser()
    assert len(parser.parse([("2007-01-01T00:00:00", "REAL-PWR-V", "?"), ("2007-01-01T00:01:00", "REAL-PWR-V", "240.1")])) == 1
    assert parser.stats.bad_value == 1


@needs_hyd
def test_real_hydraulic_faults_are_caught_and_the_right_runbook_comes_first():
    from agents.data_source import ListDataSource
    from agents.llm import FakeLLM
    from agents.router import build_router
    from tests.fakes import diagnose_generic
    profile, means = rd.hydraulic_profile(), rd.hydraulic_means()
    healthy = rd.healthy_cycles(profile)
    rules = []
    for name in rd.HYD_FILES:
        rules += flat_rules(f"REAL-HYD-{name}", [means[name][i] for i in healthy], k=6, min_rel=0.001)
    assert detect(rd.hydraulic_readings(healthy, means), rules) == []        # healthy cycles are quiet
    expected = {("cooler", 3): "Hydraulic cooler degradation", ("leak", 2): "Hydraulic internal pump leakage",
                ("valve", 73): "Hydraulic valve switching lag"}
    for (fault, grade), runbook in expected.items():
        cycles = [i for i in rd.single_fault_cycles(profile, fault) if profile[i][fault] == grade][:15]
        run = rd.hydraulic_readings(healthy + cycles, means)
        reports = build_router(FakeLLM(diagnose_generic), ListDataSource(run)).handle(detect(run, rules))
        assert reports and reports[0].runbooks_used[0] == runbook, (fault, grade)
