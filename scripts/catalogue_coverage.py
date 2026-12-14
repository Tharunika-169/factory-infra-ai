"""Print which catalogue scenarios are simulated and what blocks the rest.

  python -m scripts.catalogue_coverage
"""
from collections import Counter, defaultdict

from simulator.catalogue import load_catalogue, pending_reason
from simulator.scenarios import SCENARIOS


def main() -> None:
    catalogue = load_catalogue()
    done = [s for s in catalogue if s.id in SCENARIOS]
    print(f"Simulated and tested end to end: {len(done)} of {len(catalogue)}\n")

    by_sheet = defaultdict(lambda: [0, 0])
    for s in catalogue:
        by_sheet[s.sheet][1] += 1
        by_sheet[s.sheet][0] += s.id in SCENARIOS
    print(f"{'System':28} {'done':>4} / {'total':<5}")
    for sheet, (d, t) in by_sheet.items():
        print(f"{sheet:28} {d:>4} / {t:<5} {'#' * d}{'.' * (t - d)}")

    pending = [s for s in catalogue if s.id not in SCENARIOS]
    print(f"\nNot simulated yet: {len(pending)}  (reason is a heuristic guess)")
    for reason, n in Counter(pending_reason(s) for s in pending).most_common():
        print(f"  {n:>3}  {reason}")

    print("\nCritical scenarios still missing:")
    for s in pending:
        if s.severity == "Critical":
            print(f"  {s.id}  {s.name}")


if __name__ == "__main__":
    main()
