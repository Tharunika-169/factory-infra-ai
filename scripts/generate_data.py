"""Write simulated sensor data to CSV (plus the correct answer as JSON).

  python -m scripts.generate_data normal
  python -m scripts.generate_data WTR-01 --seed 3
"""
import argparse
import csv
import json
from dataclasses import asdict
from pathlib import Path

from simulator.scenarios import SCENARIOS, run_normal, run_scenario


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scenario", help="'normal' or one of: " + ", ".join(sorted(SCENARIOS)))
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default="data/generated")
    args = p.parse_args()

    run = run_normal(args.seed) if args.scenario == "normal" else run_scenario(args.scenario, args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = f"{args.scenario}_seed{args.seed}"

    with open(out / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "sensor_id", "system", "location", "metric", "unit", "value"])
        for r in run.readings:
            w.writerow([r.timestamp.isoformat(), r.sensor_id, r.system, r.location, r.metric, r.unit, r.value])

    if run.truth:
        truth = asdict(run.truth)
        truth["fault_start"] = run.truth.fault_start.isoformat()
        (out / f"{name}.truth.json").write_text(json.dumps(truth, indent=2))
    print(f"wrote {len(run.readings)} readings to {out / (name + '.csv')}")


if __name__ == "__main__":
    main()
