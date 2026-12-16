"""How long after a fault starts does the detector alert? Per scenario, and for CRITICAL alerts.

  python -m scripts.detection_latency            # table, slowest first
  python -m scripts.detection_latency --csv docs/detection_latency.csv
Seconds from the fault's start (the answer key) to the first alert, and to the first critical alert.
"""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor

from detector.detector import detect
from simulator.scenarios import SCENARIOS, run_scenario


def measure(sid: str, seed: int = 0) -> dict:
    run = run_scenario(sid, seed=seed)
    alerts = detect(run.readings)
    after = [a for a in alerts if a.raised_at >= run.truth.fault_start]
    first = min(after, key=lambda a: a.raised_at) if after else None
    crit = [a for a in after if a.severity == "critical"]
    firstc = min(crit, key=lambda a: a.raised_at) if crit else None
    secs = lambda a: int((a.raised_at - run.truth.fault_start).total_seconds()) if a else None
    return {"scenario": sid, "first_alert_s": secs(first), "rule": first.rule if first else "",
            "sensor": first.sensor_id if first else "", "first_critical_s": secs(firstc)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default="")
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args()
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(measure, sorted(SCENARIOS)))
    rows.sort(key=lambda r: -(r["first_alert_s"] if r["first_alert_s"] is not None else 10 ** 9))
    print(f"{'scenario':9}{'first alert':>12}{'critical':>10}  rule/sensor")
    for r in rows[: a.top]:
        print(f"{r['scenario']:9}{str(r['first_alert_s']):>12}{str(r['first_critical_s']):>10}  {r['rule']} {r['sensor']}")
    done = [r["first_alert_s"] for r in rows if r["first_alert_s"] is not None]
    crit = sorted(r["first_critical_s"] for r in rows if r["first_critical_s"] is not None)
    print(f"\nscenarios {len(rows)}, never alerted {len(rows) - len(done)}, median {sorted(done)[len(done) // 2]} s, "
          f"slowest {max(done)} s; critical alerts {len(crit)}, median {crit[len(crit) // 2] if crit else '-'} s, slowest {crit[-1] if crit else '-'} s")
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(sorted(rows, key=lambda r: r["scenario"]))


if __name__ == "__main__":
    main()
