"""Score a real LLM on the simulated scenarios (test layer C).

  python -m scripts.eval_llm --llm groq                 # all scenarios (about 100 LLM calls)
  python -m scripts.eval_llm --llm groq WTR-01 AIR-01   # just some
  python -m scripts.eval_llm --llm fake                 # the fake LLM (should score ~100%)

Needs the key for the chosen LLM (in .env). Prints a table and a summary, and writes the
full replies to docs/llm_eval_<llm>.csv so you can read what the model actually said.
"""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agents.env import load_env
from agents.evaluation import evaluate, summarize
from agents.llm_choice import CHOICES, make_llm
from simulator.scenarios import SCENARIOS
from tests.expectations import EXPECTED


def render_eval_page(llm_name: str, csv_path: Path) -> str:
    """A simple web page from the results file: green = passed, red = failed, every reply readable."""
    from html import escape as e
    rows = list(csv.DictReader(open(csv_path)))
    ok = sum(r["passed"] in ("True", "1", "true") for r in rows)
    body = "".join(
        f'<tr class="{"ok" if r["passed"] in ("True", "1", "true") else "bad"}"><td>{e(r["scenario"])}</td>'
        f'<td>{"PASS" if r["passed"] in ("True", "1", "true") else "FAIL"}</td><td>{e(r["problem"])}</td>'
        f'<td>{e(r["root_cause"])}</td></tr>' for r in rows)
    return ("<!doctype html><meta charset=utf-8><title>LLM check</title><style>body{font:15px system-ui;margin:24px}"
            "table{border-collapse:collapse;width:100%}td,th{border:1px solid #d9dee7;padding:6px 8px;text-align:left;vertical-align:top}"
            ".ok td:nth-child(2){background:#e3f6ea}.bad td:nth-child(2){background:#fde8e8;font-weight:700}</style>"
            f"<h1>LLM check: {e(llm_name)}</h1><p><b>{ok} of {len(rows)}</b> scenarios passed. "
            "PASS means: usable answer, right place, right runbook found, and the cause keyword appears.</p>"
            f"<table><tr><th>Scenario</th><th>Result</th><th>Problem the AI named</th><th>Cause it gave</th></tr>{body}</table>")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", nargs="*", help="scenario ids (default: all)")
    ap.add_argument("--llm", choices=CHOICES, default="fake")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6,
                    help="how many scenarios to ask the LLM about at the same time (faster; use 1 if you hit rate limits)")
    ap.add_argument("--llm-led", action="store_true", help="the LLM is the boss: it looks things up itself, the code only checks and flags AI mistakes")
    ap.add_argument("--agentic", action="store_true", help="let the LLM ask for more data through read-only tools")
    ap.add_argument("--merge", action="store_true",
                    help="update only the named scenarios in the existing results file (after a rate-limit failure)")
    args = ap.parse_args()
    load_env()
    llm, description = make_llm(args.llm, args.agentic, args.llm_led)
    print(f"Using {description}\n")
    ids = args.scenarios or sorted(SCENARIOS)
    scores = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(evaluate, sid, llm, EXPECTED[sid], args.seed, args.agentic, args.llm_led) for sid in ids]
        for sid, future in zip(ids, futures):          # printed in order, but all are running at once
            s = future.result()
            scores.append(s)
            flag = "ok  " if s.passed else "FAIL"
            print(f"{flag} {sid:7} json={int(s.json_ok)} loc={int(s.location_ok)} agree={int(s.agreed)} "
                  f"runbook={int(s.runbook_ok)} cause={int(s.cause_ok)}  {s.problem[:50]}", flush=True)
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
    page = out.with_suffix(".html")
    page.write_text(render_eval_page(args.llm, out))
    print(f"\nFull replies: {out}\nOpen this page in your browser: {page}")


if __name__ == "__main__":
    main()
