"""Write a web page of fault reports: where, likely cause, steps, evidence, warnings, answer key.

  python -m scripts.make_report_page                          # all 103 scenarios, fake LLM (instant)
  python -m scripts.make_report_page --llm gemma WTR-01 TMP-01   # real answers from an AI, chosen scenarios
  open docs/fault_reports.html

The tag at the top of each card is the scenario id. Read-only: for Approve/Reject use scripts.serve_reports.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from html import escape as e
from pathlib import Path

from agents.data_source import ListDataSource
from agents.env import load_env
from agents.llm_choice import CHOICES, make_llm
from agents.report_store import ReportStore
from agents.report_view import render_page
from agents.router import build_router
from detector.detector import detect
from simulator.scenarios import SCENARIOS, run_scenario


def reports_for(sid: str, llm, seed: int = 0):
    run = run_scenario(sid, seed=seed)
    return run.truth, build_router(llm, ListDataSource(run.readings)).handle(detect(run.readings))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", nargs="*")
    ap.add_argument("--llm", choices=CHOICES, default="fake")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="docs/fault_reports.html")
    args = ap.parse_args()
    load_env()
    llm, description = make_llm(args.llm)
    print(f"Using {description}")
    ids = args.scenarios or sorted(SCENARIOS)
    store, keys = ReportStore(), {}
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for sid, (truth, reports) in zip(ids, pool.map(lambda i: reports_for(i, llm), ids)):
            for r in reports:
                store.save(r, reason=sid)
            keys[sid] = f"{truth.problem} @ {truth.location}"
            print(f"{sid}: {len(reports)} report(s)", flush=True)
    rows = sorted(store.list(), key=lambda r: r["reason"])
    page = render_page(rows, static=True)
    key_html = "".join(f"<tr><td>{e(k)}</td><td>{e(v)}</td></tr>" for k, v in sorted(keys.items()))
    page = page.replace("</style>", "table{border-collapse:collapse}td{border:1px solid #d9dee7;padding:3px 8px}</style>", 1)
    page += (f"<h2>Answer key (what was really wrong)</h2><table>{key_html}</table>"
             f"<p><small>Written by: {e(description)}</small></p>")
    Path(args.out).write_text(page)
    print(f"{len(rows)} reports. Open: {args.out}")


if __name__ == "__main__":
    main()
