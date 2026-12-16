"""Do all 103 scenarios still get detected when the data is rough like a real sensor feed?

  python -m scripts.robustness_sweep [--seeds 3]
Per scenario: detected on clean data, detected on rough data (coloured noise + glitches), first alert not before
the fault started (no false alarm), and how much later the rough-data alert came.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor

from detector.detector import detect
from simulator.factory import build_factory
from simulator.realism import roughen
from simulator.scenarios import SCENARIOS, run_scenario


def check(sid: str, seed: int) -> dict:
    run = run_scenario(sid, seed=seed)
    clean = detect(run.readings)
    rough = detect(roughen(run.readings, build_factory(), seed=seed, glitch_rate=0.002))
    first = lambda al: min((a.raised_at for a in al), default=None)
    fc, fr = first(clean), first(rough)
    return {"scenario": sid, "seed": seed, "clean": bool(clean), "rough": bool(rough),
            "early": bool(rough) and fr < run.truth.fault_start,
            "delay_s": int((fr - fc).total_seconds()) if fc and fr else None}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, default=3)
    a = ap.parse_args()
    jobs = [(s, seed) for s in sorted(SCENARIOS) for seed in range(a.seeds)]
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(lambda j: check(*j), jobs))
    missed = [r for r in rows if not r["rough"]]
    early = [r for r in rows if r["early"]]
    delays = sorted(r["delay_s"] for r in rows if r["delay_s"] is not None)
    print(f"runs {len(rows)} | missed on rough data {len(missed)} | alarms before the fault {len(early)} | "
          f"extra delay median {delays[len(delays) // 2]} s, worst {delays[-1]} s")
    for r in missed + early:
        print("  ", r)


if __name__ == "__main__":
    main()
