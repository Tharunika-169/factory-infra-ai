"""Run one simulated problem through the whole live chain and save the reports.

  python -m scripts.run_demo WTR-01                 # fake LLM (free, no key)
  python -m scripts.run_demo WTR-01 --llm open      # free open-source model (Ollama by default)
  python -m scripts.run_demo WTR-01 --llm real      # real Claude (needs ANTHROPIC_API_KEY)
  python -m scripts.serve_reports                   # then look at them in the browser
"""
import argparse

from agents.data_source import ListDataSource
from agents.dispatcher import Dispatcher
from agents.env import load_env
from agents.llm import FakeLLM
from agents.pipeline import run_live
from agents.report_store import ReportStore
from agents.router import build_router
from agents.runner import PriorityRunner
from detector.detector import Detector
from simulator.scenarios import SCENARIOS, run_scenario


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", choices=sorted(SCENARIOS))
    ap.add_argument("--llm", choices=["fake", "open", "groq", "grok", "real"], default="fake")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--db", default="data/reports.db")
    args = ap.parse_args()
    load_env()                      # reads keys from the .env file, if there is one

    if args.llm == "open":
        from agents.open_llm import OpenLLM
        llm = OpenLLM()
        print(f"Using a free open-source LLM: {llm.model} at {llm.base_url}")
    elif args.llm == "groq":
        from agents.open_llm import OpenLLM
        llm = OpenLLM.groq()
        print(f"Using Groq (free tier, open model): {llm.model}")
    elif args.llm == "grok":
        from agents.open_llm import OpenLLM
        llm = OpenLLM.grok()
        print(f"Using Grok (xAI): {llm.model}")
    elif args.llm == "real":
        from agents.anthropic_llm import AnthropicLLM
        llm = AnthropicLLM()
        print(f"Using the real LLM: {llm.model}")
    else:
        from tests.fakes import diagnose_generic
        llm = FakeLLM(diagnose_generic)
        print("Using the FAKE LLM (it copies from the prompt)")

    run = run_scenario(args.scenario, seed=args.seed)
    store = ReportStore(args.db)
    with PriorityRunner(workers=4) as runner:
        dispatcher = Dispatcher(build_router(llm, ListDataSource(run.readings)), runner=runner, store=store)
        dispatches = run_live(run.readings, Detector(), dispatcher)
        for d in dispatches:
            r = d.report
            print(f"\n[{d.at:%H:%M:%S}] {d.reason.upper()} -> {r.system}: {r.problem}")
            print(f"  where: {r.location}\n  cause: {r.root_cause}")
            for s in r.recommended_steps:
                print(f"  - {s}")
            for w in r.warnings:
                print(f"  ! {w}")
    print(f"\nAnswer key: {run.truth.problem} @ {run.truth.location}")
    print(f"Saved {len(dispatches)} report(s) to {args.db}. View: python -m scripts.serve_reports --db {args.db}")


if __name__ == "__main__":
    main()
