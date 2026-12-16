"""Score a real LLM on the simulated scenarios (test layer C).

  python -m scripts.eval_llm --llm groq                 # all scenarios (about 100 LLM calls)
  python -m scripts.eval_llm --llm groq WTR-01 AIR-01   # just some
  python -m scripts.eval_llm --llm fake                 # the fake LLM (should score ~100%)

Needs the key for the chosen LLM (in .env). Prints a table and a summary, and writes the
full replies to docs/llm_eval_<llm>.csv so you can read what the model actually said.
"""
import argparse
import csv
from pathlib import Path

from agents.env import load_env
from agents.evaluation import evaluate, summarize
from agents.llm_choice import CHOICES, make_llm
from simulator.scenarios import SCENARIOS
from tests.expectations import EXPECTED


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", nargs="*", help="scenario ids (default: all)")
    ap.add_argument("--llm", choices=CHOICES, default="fake")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--merge", action="store_true",
                    help="update only the named scenarios in the existing results file (after a rate-limit failure)")
    args = ap.parse_args()
    load_env()
    llm, description = make_llm(args.llm)
    print(f"Using {description}\n")
    ids = args.scenarios or sorted(SCENARIOS)
    scores = []
    for sid in ids:
        s = evaluate(sid, llm, EXPECTED[sid], seed=args.seed)
        scores.append(s)
        flag = "ok  " if s.passed else "FAIL"
        print(f"{flag} {sid:7} json={int(s.json_ok)} loc={int(s.location_ok)} agree={int(s.agreed)} "
              f"runbook={int(s.runbook_ok)} cause={int(s.cause_ok)}  {s.problem[:50]}")
    print("\n" + summarize(scores))
    out = Path("docs") / f"llm_eval_{args.llm}.csv"
    out.parent.mkdir(exist_ok=True)
    header = ["scenario", "passed", "json_ok", "location_ok", "agreed", "runbook_ok", "cause_ok", "problem", "root_cause"]
    rows = {s.scenario: [s.scenario, s.passed, s.json_ok, s.location_ok, s.agreed, s.runbook_ok, s.cause_ok,
                         s.problem, s.root_cause] for s in scores}
    if args.merge and out.exists():
        old = {r[0]: r for r in list(csv.reader(open(out)))[1:]}
        old.update({k: [str(c) for c in v] for k, v in rows.items()})
        rows = old
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for key in sorted(rows):
            w.writerow(rows[key])
    print(f"\nFull replies: {out}")


if __name__ == "__main__":
    main()
