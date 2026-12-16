"""Critical faults must be reported fast: early-warning (rise / fall) rules and a shorter wait for critical limits."""
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from detector.config import rules_from_json, rules_to_json
from detector.detector import Detector, detect
from detector.rules import CRITICAL_PERSIST_S, Rule, default_rules
from scripts.detection_latency import measure
from simulator.factory import build_factory
from simulator.models import Reading
from simulator.realism import roughen
from simulator.scenarios import SCENARIOS, run_normal, run_scenario

T0 = datetime(2026, 1, 5)


def _feed(rule, values, step=10):
    d, out = Detector([rule]), []
    for i, v in enumerate(values):
        ts = T0 + timedelta(seconds=step * i)
        out += d.update(ts, [Reading(ts, "S", "x", "Here", "temperature", "C", v)])
    return out


def test_rise_rule_fires_on_a_fast_climb_only():
    rule = Rule("S", "rise", 6.0, window_s=120, persist_s=0, severity="critical")
    assert _feed(rule, [100 + 0.1 * i for i in range(60)]) == []                       # slow warm-up: fine
    assert _feed(rule, [100 - 0.5 * i for i in range(60)]) == []                       # falling is not a rise
    assert _feed(rule, [100.0] * 20 + [100 + 1.0 * i for i in range(40)])              # +6 C in 2 minutes: alert


def test_fall_rule_fires_on_a_fast_drop_only():
    rule = Rule("S", "fall", 6.0, window_s=60, persist_s=0)
    assert _feed(rule, [50 + 0.5 * i for i in range(40)]) == []
    assert _feed(rule, [50.0] * 10 + [50 - 2.0 * i for i in range(15)])


def test_new_rule_kinds_survive_json_and_need_a_window():
    rules = [Rule("S", "rise", 6.0, window_s=120, persist_s=30, severity="critical"), Rule("T", "fall", 6.0, window_s=60)]
    assert rules_from_json(rules_to_json(rules)) == rules
    with pytest.raises(ValueError):
        rules_from_json([{"sensor_id": "S", "kind": "rise", "limit": 5}])


def test_oven_zones_have_an_early_warning_rule():
    kinds = {(r.sensor_id, r.kind) for r in default_rules()}
    assert ("TMP-OVEN-Z1", "rise") in kinds and ("TMP-OVEN-Z2", "rise") in kinds


def test_critical_limits_wait_one_minute_not_two():
    crit = [r for r in default_rules() if r.severity == "critical" and r.kind in ("high", "low")]
    assert crit and all(r.persist_s <= CRITICAL_PERSIST_S for r in crit)


@pytest.mark.parametrize("scenario,limit_s", [("TMP-01", 150), ("PWR-12", 150), ("STM-02", 90), ("PWR-03", 70)])
def test_slow_critical_faults_are_now_reported_quickly(scenario, limit_s):
    assert measure(scenario)["first_critical_s"] <= limit_s


def test_every_critical_scenario_gets_a_critical_alert_within_three_minutes():
    slow = {}
    for sid in sorted(SCENARIOS):
        m = measure(sid)
        if m["first_critical_s"] is not None and m["first_critical_s"] > 180:
            slow[sid] = m["first_critical_s"]
    assert slow == {}


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_early_warning_rules_do_not_cause_false_alarms_on_normal_or_rough_data(seed):
    run = run_normal(seed=seed, duration_s=8 * 3600)
    assert detect(run.readings) == []
    assert detect(roughen(run.readings, build_factory(), seed=seed, glitch_rate=0.005)) == []


def test_the_oven_alert_arrives_before_the_old_limit_would_have_fired():
    run = run_scenario("TMP-01")
    first = min((a for a in detect(run.readings) if a.sensor_id == "TMP-OVEN-Z2"), key=lambda a: a.raised_at)
    assert first.rule == "rise" and first.severity == "critical" and first.value < 195.0   # below the 195 C limit


# ---------- a hard limit alerts almost immediately ----------

def _oven_run(z2_after_s, value_delta, n_readings):
    run = run_normal(seed=0, duration_s=3600)
    cut = run.readings[0].timestamp + timedelta(seconds=z2_after_s)
    out, hit = [], 0
    for r in run.readings:
        if r.sensor_id == "TMP-OVEN-Z2" and r.timestamp >= cut and hit < n_readings:
            r = replace(r, value=r.value + value_delta)
            hit += 1
        out.append(r)
    return out, cut


def test_oven_above_190_is_a_critical_alert_within_20_seconds():
    """Someone changes the setting: from the moment it stays above 190 C the alert comes in 10-20 s, as critical."""
    readings, cut = _oven_run(1800, 15.0, 60)                       # 180 -> 195 C and it stays there
    alert = min((a for a in detect(readings) if a.rule == "high"), key=lambda a: a.raised_at)
    assert alert.severity == "critical" and (alert.raised_at - cut).total_seconds() <= 20 and alert.value > 190


def test_one_lone_bad_reading_above_190_does_not_raise_a_critical_alarm():
    """A single wild reading (a faulty sensor, not a hot oven) is ignored; two in a row are not."""
    one, _ = _oven_run(1800, 30.0, 1)
    two, _ = _oven_run(1800, 30.0, 2)
    assert [a for a in detect(one) if a.rule == "high"] == []
    assert [a for a in detect(two) if a.rule == "high"]


def test_both_oven_zones_use_the_same_hard_limit():
    hard = {r.sensor_id: r for r in default_rules() if r.kind == "high" and r.sensor_id.startswith("TMP-OVEN-Z")}
    assert {k: (v.limit, v.persist_s, v.severity) for k, v in hard.items()} == {
        "TMP-OVEN-Z1": (190.0, 10, "critical"), "TMP-OVEN-Z2": (190.0, 10, "critical")}
