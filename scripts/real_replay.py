"""Replay REAL hydraulic-rig data through the whole chain (detector -> agents -> reports).

  python -m scripts.real_replay leak --grade 2 --llm groq
  python -m scripts.real_replay cooler --grade 3

Limits are learned from the rig's healthy cycles (detector/calibrate.py); the real fault cycles
then play in one per minute. Needs the data: python -m scripts.fetch_real_data
"""
import argparse

from agents.data_source import ListDataSource
from agents.dispatcher import Dispatcher
from agents.env import load_env
from agents.llm_choice import CHOICES, make_llm
from agents.pipeline import run_live
from agents.router import build_router
from detector.calibrate import flat_rules
from detector.detector import Detector
from simulator import realdata as rd


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fault", choices=["cooler", "valve", "leak", "accumulator"])
    ap.add_argument("--grade", type=int, required=True, help="e.g. cooler 3 or 20, valve 73/80/90, leak 1/2, accumulator 90/100/115")
    ap.add_argument("--llm", choices=CHOICES, default="fake")
    ap.add_argument("--cycles", type=int, default=15, help="how many fault cycles to play")
    args = ap.parse_args()
    load_env()
    if not rd.available("hydraulic"):
        raise SystemExit("data missing: run  python -m scripts.fetch_real_data")
    profile, means = rd.hydraulic_profile(), rd.hydraulic_means()
    healthy = rd.healthy_cycles(profile)
    cycles = [i for i in rd.single_fault_cycles(profile, args.fault) if profile[i][args.fault] == args.grade][:args.cycles]
    if not cycles:
        raise SystemExit("no cycles with that fault/grade")
    rules = []
    for name in rd.HYD_FILES:
        rules += flat_rules(f"REAL-HYD-{name}", [means[name][i] for i in healthy], k=6, min_rel=0.001)
    readings = rd.hydraulic_readings(healthy + cycles, means)
    llm, description = make_llm(args.llm)
    print(f"Using {description}\nReal {args.fault} fault, grade {args.grade}: {len(healthy)} healthy cycles, then {len(cycles)} faulty ones\n")
    router = build_router(llm, ListDataSource(readings))
    for d in run_live(readings, Detector(rules), Dispatcher(router)):
        r = d.report
        print(f"[{d.at:%H:%M}] {d.reason.upper()} -> {r.system}: {r.problem}\n  where: {r.location}\n  cause: {r.root_cause}")
        print("  runbooks:", ", ".join(r.runbooks_used))
        for s in r.recommended_steps:
            print(f"  - {s}")
        for w in r.warnings:
            print(f"  ! {w}")


if __name__ == "__main__":
    main()
