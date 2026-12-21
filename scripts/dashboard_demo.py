"""Fill the dashboard with example runs, then show it.

  python -m scripts.dashboard_demo --serve          # runs, then opens http://127.0.0.1:8000/dashboard
  python -m scripts.dashboard_demo --llm gemma      # real AI reports (slower)
  python -m scripts.dashboard_demo WTR-01 PWR-01    # choose the problems

Normal runs (nothing wrong) show GREEN; runs with a fault show RED until an engineer decides.
"""
import argparse
import webbrowser

from agents.data_source import ListDataSource
from agents.dispatcher import Dispatcher
from agents.env import load_env
from agents.llm_choice import CHOICES, make_llm
from agents.pipeline import run_recorded
from agents.report_store import ReportStore
from agents.router import build_router
from detector.detector import Detector
from scripts.serve_reports import make_server
from simulator.scenarios import run_normal, run_scenario

DEFAULT = ["WTR-01", "TMP-01", "PWR-01", "MCH-01", "AIR-04", "XSY-01"]


def fill_demo(store: ReportStore, scenarios: list[str], llm) -> None:
    """Process a few simulated runs (and two normal days) so the dashboard has something to show."""
    jobs = [("normal day (nothing wrong)", run_normal(seed=1, duration_s=2 * 3600).readings)]
    for sid in scenarios:
        jobs.append((sid, run_scenario(sid).readings))
        if sid == scenarios[len(scenarios) // 2]:
            jobs.append(("normal day again", run_normal(seed=2, duration_s=2 * 3600).readings))
    for name, readings in jobs:
        dispatcher = Dispatcher(build_router(llm, ListDataSource(readings)), store=store)
        run_recorded(store, name, readings, Detector(), dispatcher)
        print(f"processed: {name}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", nargs="*", default=DEFAULT)
    ap.add_argument("--llm", choices=CHOICES, default="fake")
    ap.add_argument("--db", default="data/demo.db", help="separate from your real reports database")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--serve", action="store_true")
    args = ap.parse_args()
    load_env()
    llm, description = make_llm(args.llm)
    print(f"Using {description}")
    store = ReportStore(args.db)
    fill_demo(store, args.scenarios, llm)
    url = f"http://127.0.0.1:{args.port}/dashboard"
    print(f"Done. Dashboard: {url}   (or: python -m scripts.serve_reports --db {args.db})")
    if args.serve:
        server = make_server(store, args.port, health_file="data/health.json")
        webbrowser.open(url)
        print("Serving. Press Ctrl+C to stop.")
        server.serve_forever()


if __name__ == "__main__":
    main()
