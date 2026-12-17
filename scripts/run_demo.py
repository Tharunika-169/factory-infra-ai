"""Run one simulated problem through the whole live chain and save the reports.

  python -m scripts.run_demo WTR-01                 # fake LLM (free, no key)
  python -m scripts.run_demo WTR-01 --llm open      # free open-source model (Ollama by default)
  python -m scripts.run_demo WTR-01 --realistic     # add real-sensor roughness (glitches, drifting noise)
  python -m scripts.run_demo WTR-01 --llm gemini    # or ollama | openrouter | groq (keys in .env)
  python -m scripts.run_demo WTR-01 --llm real      # real Claude (needs ANTHROPIC_API_KEY)
  python -m scripts.serve_reports                   # then look at them in the browser
"""
from agents.embeddings import make_embedder
import argparse

from agents.data_source import ListDataSource
from agents.dispatcher import Dispatcher
from agents.env import load_env
from agents.llm_choice import CHOICES, make_llm
from agents.pipeline import run_recorded
from agents.report_store import ReportStore
from agents.router import build_router
from agents.runner import PriorityRunner
from detector.detector import Detector
from simulator.scenarios import SCENARIOS, run_scenario


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", choices=sorted(SCENARIOS))
    ap.add_argument("--llm", choices=CHOICES, default="fake")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--embedder", default="none", choices=["none", "auto", "hashing", "fastembed", "gemini"],
                    help="runbook search: none = BM25 words only; others add meaning-based search (hybrid)")
    ap.add_argument("--llm-led", action="store_true", help="the LLM is the boss: it looks things up itself, the code only checks and flags AI mistakes")
    ap.add_argument("--agentic", action="store_true", help="the LLM may ask for more data through read-only tools")
    ap.add_argument("--realistic", action="store_true", help="roughen the data like a real sensor feed")
    ap.add_argument("--db", default="data/reports.db")
    args = ap.parse_args()
    load_env()                      # reads keys from the .env file, if there is one

    llm, description = make_llm(args.llm, args.agentic, args.llm_led)
    print(f"Using {description}")

    run = run_scenario(args.scenario, seed=args.seed)
    readings = run.readings
    if args.realistic:
        from simulator.factory import build_factory
        from simulator.realism import roughen
        readings = roughen(readings, build_factory(), seed=args.seed)
    store = ReportStore(args.db)
    with PriorityRunner(workers=4) as runner:
        router = build_router(llm, ListDataSource(readings), embedder=make_embedder(args.embedder))
        if args.agentic or args.llm_led:
            from agents.router import set_agentic
            set_agentic(router, max_tool_calls=6 if args.llm_led else 4, llm_led=args.llm_led)
        dispatcher = Dispatcher(router, runner=runner, store=store)
        dispatches = run_recorded(store, args.scenario, readings, Detector(), dispatcher)
        for d in dispatches:
            r = d.report
            print(f"\n[{d.at:%H:%M:%S}] {d.reason.upper()} -> {r.system}: {r.problem}")
            print(f"  where: {r.location}\n  cause: {r.root_cause}")
            for s in r.recommended_steps:
                print(f"  - {s}")
            for w in r.warnings:
                print(f"  ! {w}")
            for t in r.trace:
                print(f"  ? asked: {t[:150]}")
    print(f"\nAnswer key: {run.truth.problem} @ {run.truth.location}")
    print(f"Saved {len(dispatches)} report(s) to {args.db}. View: python -m scripts.serve_reports --db {args.db}")


if __name__ == "__main__":
    main()
