"""Test the detector on REAL data (see simulator/realdata.py) and write docs/real_data_report.md.

  python -m scripts.fetch_real_data      # once
  python -m scripts.real_eval

1. FALSE ALARMS on data nobody simulated: limits are learned from the first part of the history and
   counted on the later part (which the calibration never saw). Flat limits vs learned bands.
2. REAL FAULTS: limits learned from the rig's healthy cycles, then each labelled fault grade is
   played in and we see whether, and by which sensors, it is caught.
"""
import statistics
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from detector.calibrate import auto_calibrate, band_rules, flat_rules, quantile_rules
from detector.detector import Detector, detect
from simulator import realdata as rd

OUT = Path(__file__).resolve().parents[1] / "docs" / "real_data_report.md"


def split(readings, sensor, cutoff):
    train = [(r.timestamp, r.value) for r in readings if r.sensor_id == sensor and r.timestamp < cutoff]
    test = [r for r in readings if r.sensor_id == sensor and r.timestamp >= cutoff]
    return train, test


def alarms(rules, readings):
    return len(detect(readings, rules))


def false_alarm_table(name, readings, sensors, cutoff, k_values, persist_s):
    rows = []
    test_days = None
    for sensor in sensors:
        train, test = split(readings, sensor, cutoff)
        test_days = (test[-1].timestamp - test[0].timestamp).days + 1
        for label, make in [("flat limits", lambda k: flat_rules(sensor, [v for _, v in train], k=k, persist_s=persist_s)),
                            ("daily bands", lambda k: band_rules(sensor, train, k=k, persist_s=persist_s)),
                            ("weekly bands", lambda k: band_rules(sensor, train, k=k, weekly=True, persist_s=persist_s)),
                            ("top quantile", lambda k: quantile_rules(sensor, [v for _, v in train], q=0.999,
                                                                      margin=1 + k / 20, persist_s=persist_s))]:
            for k in k_values:
                rows.append((name, sensor, label, k, alarms(make(k), test), test_days, len(test)))
        history = [r for r in readings if r.sensor_id == sensor and r.timestamp < cutoff]
        rules, chosen = auto_calibrate(sensor, history, persist_s=persist_s)
        rows.append((name, sensor, f"AUTO: {chosen}", "-", alarms(rules, test), test_days, len(test)))
    return rows


def hydraulic_rows(min_rel):
    profile, means = rd.hydraulic_profile(), rd.hydraulic_means()
    healthy = rd.healthy_cycles(profile)
    base = rd.hydraulic_readings(healthy, means)
    rules = []
    for name in rd.HYD_FILES:
        rules += flat_rules(f"REAL-HYD-{name}", [means[name][i] for i in healthy], k=6, min_rel=min_rel, persist_s=120)
    out = []
    grades = [("cooler", 20), ("cooler", 3), ("valve", 90), ("valve", 80), ("valve", 73),
              ("leak", 1), ("leak", 2), ("accumulator", 115), ("accumulator", 100), ("accumulator", 90)]
    for fault, grade in grades:
        cycles = [i for i in rd.single_fault_cycles(profile, fault) if profile[i][fault] == grade]
        if len(cycles) < 3:
            continue
        run = rd.hydraulic_readings(healthy + cycles, means)
        alerts = [a for a in detect(run, rules)
                  if a.raised_at >= rd.HYD_START + timedelta(seconds=60 * len(healthy))]
        caught = Counter(a.sensor_id.removeprefix("REAL-HYD-") for a in alerts)
        out.append((fault, grade, len(cycles), sorted(caught)))
    # false alarms: the healthy cycles themselves, replayed
    quiet = len(detect(base, rules))
    return out, quiet, len(healthy)


CORRECT = {"cooler": "Hydraulic cooler degradation", "valve": "Hydraulic valve switching lag",
           "leak": "Hydraulic internal pump leakage", "accumulator": "Hydraulic accumulator pressure loss"}


def chain_rows():
    """Play each real fault through detector + agents (fake LLM: this checks detection and runbook
    retrieval, not the LLM) and see which runbook comes first."""
    from agents.data_source import ListDataSource
    from agents.llm import FakeLLM
    from agents.router import build_router
    from tests.fakes import diagnose_generic
    profile, means = rd.hydraulic_profile(), rd.hydraulic_means()
    healthy = rd.healthy_cycles(profile)
    rules = []
    for name in rd.HYD_FILES:
        rules += flat_rules(f"REAL-HYD-{name}", [means[name][i] for i in healthy], k=6, min_rel=0.001, persist_s=120)
    out = []
    for fault, grade in [("cooler", 20), ("cooler", 3), ("valve", 90), ("valve", 80), ("valve", 73),
                         ("leak", 1), ("leak", 2), ("accumulator", 115), ("accumulator", 100), ("accumulator", 90)]:
        cycles = [i for i in rd.single_fault_cycles(profile, fault) if profile[i][fault] == grade][:15]
        if not cycles:
            continue
        run = rd.hydraulic_readings(healthy + cycles, means)
        reports = build_router(FakeLLM(diagnose_generic), ListDataSource(run)).handle(detect(run, rules))
        first = reports[0].runbooks_used[0] if reports and reports[0].runbooks_used else None
        verdict = "no alarm" if not reports else ("RIGHT" if first == CORRECT[fault] else f"WRONG: {first}")
        out.append((fault, grade, verdict))
    return out


def main() -> None:
    lines = ["# Real-data report", "",
             "Generated by `python -m scripts.real_eval`. Data: UCI public datasets (CC BY 4.0), see `simulator/realdata.py`.",
             "These are NOT car-factory data; they are real signals with real noise, rhythms and gaps.", ""]
    if rd.available("power"):
        power = rd.load_power("2007-01-01", "2008-01-01")
        rows = false_alarm_table("household power", power, ["REAL-PWR-V", "REAL-PWR-KW"],
                                 datetime(2007, 7, 1), [4, 6, 8], persist_s=120)
        lines += ["## 1a. False alarms on real mains data", "",
                  "Learned on Jan-Jun 2007, counted on Jul-Dec 2007 (never seen). 1-minute data, 2-minute persistence.", "",
                  "| signal | rule type | k | alarms in 6 months |", "|---|---|---|---|"]
        lines += [f"| {r[1]} | {r[2]} | {r[3]} | {r[4]} |" for r in rows]
        lines.append("")
    if rd.available("building"):
        b = rd.load_building()
        rows = false_alarm_table("building", b, ["REAL-BLD-T", "REAL-BLD-RH"], datetime(2016, 3, 1), [4, 6, 8], persist_s=600)
        lines += ["## 1b. False alarms on real building temperature and humidity", "",
                  "Learned on Jan-Feb 2016, counted on Mar-May 2016 (a season change the calibration never saw). 10-minute data.", "",
                  "| signal | rule type | k | alarms in 3 months |", "|---|---|---|---|"]
        lines += [f"| {r[1]} | {r[2]} | {r[3]} | {r[4]} |" for r in rows]
        lines.append("")
    if rd.available("hydraulic"):
        wide, quiet, n = hydraulic_rows(0.01)
        tight, quiet_t, _ = hydraulic_rows(0.001)
        lines += ["## 2. Real faults on the hydraulic test rig", "",
                  f"Limits learned from the rig's {n} fully healthy cycles only (flat limits, k=6). "
                  f"Two safety margins: at least 1 % of the level, or only 0.1 %. Alarms while replaying the healthy cycles themselves: "
                  f"{quiet} (1 %) and {quiet_t} (0.1 %). **Only {n} healthy cycles exist, so false alarms of the 0.1 % setting "
                  "on a longer run cannot be measured here.**", "",
                  "| fault | grade | cycles | alarmed with 1 % margin | alarmed with 0.1 % margin |", "|---|---|---|---|---|"]
        lines += [f"| {f} | {g} | {c} | {', '.join(s) or '**nothing**'} | {', '.join(t[3]) or '**nothing**'} |"
                  for (f, g, c, s), t in zip(wide, tight)]
        lines += ["", "Grades: cooler 20 = reduced, 3 = near total failure (% efficiency); valve 90/80/73 = lag to near failure (% switching); "
                  "leak 1 = weak, 2 = severe; accumulator 115/100/90 = pressure loss (bar, optimal 130).", ""]
        lines += ["## 3. Real faults through the whole chain (detector + agents, 0.1 % margin)", "",
                  "Which runbook the agent put first. The runbooks carry a sensor signature (which sensors alarm for that problem).", "",
                  "| fault | grade | result |", "|---|---|---|"]
        lines += [f"| {f} | {g} | {v} |" for f, g, v in chain_rows()]
        lines.append("")
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nwritten to {OUT}")


if __name__ == "__main__":
    main()
