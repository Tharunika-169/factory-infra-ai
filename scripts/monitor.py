"""Watch a data feed and produce reports (the always-on mode).

  # replay a file once (e.g. an export from the plant historian), then stop
  python -m scripts.monitor --feed data/export.csv --llm groq

  # keep watching a file that another program keeps appending to
  python -m scripts.monitor --feed data/live.csv --follow --poll 5 --llm groq

Feed format: CSV with header  timestamp,tag,value   (see agents/feed.py).
Reports go to the report database; look at them with  python -m scripts.serve_reports
"""
import argparse
import os
import time
from pathlib import Path

from agents.dispatcher import Dispatcher
from agents.env import load_env
from agents.feed import CsvTail, FeedParser, load_tag_map
from agents.historian import SqliteHistorian
from agents.live import LiveMonitor
from agents.llm_choice import CHOICES, make_llm
from agents.report_store import ReportStore
from agents.health import Health
from agents.notify import notifier_from_env
from agents.resilient_llm import ResilientLLM
from agents.router import attach_memory, build_router, set_agentic
from agents.runner import PriorityRunner
from detector.config import load_rules
from detector.detector import Detector


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--feed", required=True, help="CSV file: timestamp,tag,value")
    ap.add_argument("--tag-map", help="JSON mapping plant tags to our sensor ids (optional)")
    ap.add_argument("--rules", help="JSON rules file (default: the built-in example rules)")
    ap.add_argument("--llm", choices=CHOICES, default="fake")
    ap.add_argument("--db", default="data/reports.db")
    ap.add_argument("--history", default="data/history.db", help="where readings are kept for the agents")
    ap.add_argument("--health", default="data/health.json", help="status file (served at /health by serve_reports)")
    ap.add_argument("--stale", type=float, default=600.0, help="seconds without new readings before an alarm")
    ap.add_argument("--embedder", default="none", choices=["none", "auto", "hashing", "fastembed", "gemini"],
                    help="runbook search: none = BM25 words only; others add meaning-based search (hybrid)")
    ap.add_argument("--llm-led", action="store_true", help="the LLM is the boss: it looks things up itself, the code only checks and flags AI mistakes")
    ap.add_argument("--agentic", action="store_true", help="the LLM may ask for more data through read-only tools")
    ap.add_argument("--follow", action="store_true", help="keep watching for new rows")
    ap.add_argument("--poll", type=float, default=5.0, help="seconds between checks when following")
    args = ap.parse_args()
    load_env()

    llm, description = make_llm(args.llm, args.agentic, args.llm_led)
    llm = ResilientLLM(llm)                       # a down/rate-limited provider is skipped, reports stay code-only
    print(f"Using {description}")
    notifier = notifier_from_env(os.environ)
    health = Health(stale_after_s=args.stale)
    parser = FeedParser(tag_map=load_tag_map(args.tag_map) if args.tag_map else None)
    historian = SqliteHistorian(args.history)
    tail = CsvTail(args.feed, parser)
    store = ReportStore(args.db)
    with PriorityRunner(workers=4) as runner:
        router = build_router(llm, historian, embedder=make_embedder(args.embedder))
        attach_memory(router, store)
        if args.agentic or args.llm_led:
            set_agentic(router, max_tool_calls=6 if args.llm_led else 4, llm_led=args.llm_led)               # past engineer decisions go into the prompt
        dispatcher = Dispatcher(router, runner=runner, store=store, notifier=notifier)
        detector = Detector(load_rules(args.rules)) if args.rules else Detector()
        monitor = LiveMonitor(detector, dispatcher, historian)
        try:
            was_stalled = False
            while True:
                new_rows = 0
                try:                                   # one bad batch must not kill the always-on loop
                    rows = tail.poll()
                    new_rows = len(rows)
                    run_id = store.start_run(Path(args.feed).name, "feed") if rows else None
                    alerts_before = monitor.detector.alerts_raised
                    batch = monitor.process(rows)
                    if run_id:                         # one line on the dashboard per batch of new data
                        store.finish_run(run_id, new_rows, monitor.detector.alerts_raised - alerts_before, len(batch))
                    for d in batch:
                        r = d.report
                        print(f"[{d.at:%Y-%m-%d %H:%M:%S}] {d.reason.upper()} -> {r.system}: {r.problem} @ {r.location}")
                except Exception as err:
                    health.error(err)
                    print(f"error (continuing): {type(err).__name__}: {err}")
                health.beat(new_rows)
                if args.follow and health.stalled() and not was_stalled:
                    was_stalled = True                 # tell people ONCE that the data stopped
                    notifier.send("Factory AI: no new sensor data", f"Nothing received for over {args.stale:.0f} s.")
                elif new_rows:
                    was_stalled = False
                health.write(args.health)
                if not args.follow:
                    break
                time.sleep(args.poll)
        except KeyboardInterrupt:
            print("stopping...")
        for d in monitor.finish():
            r = d.report
            print(f"[{d.at:%Y-%m-%d %H:%M:%S}] {d.reason.upper()} -> {r.system}: {r.problem} @ {r.location}")
    print(parser.stats.summary())
    if parser.stats.unknown_tags:
        print("Unknown tags (add them to the tag map):", ", ".join(sorted(parser.stats.unknown_tags)[:10]))
    print(f"Reports saved in {args.db}. View: python -m scripts.serve_reports --db {args.db}")


if __name__ == "__main__":
    main()
