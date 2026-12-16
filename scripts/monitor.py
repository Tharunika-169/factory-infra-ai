"""Watch a data feed and produce reports (the always-on mode).

  # replay a file once (e.g. an export from the plant historian), then stop
  python -m scripts.monitor --feed data/export.csv --llm groq

  # keep watching a file that another program keeps appending to
  python -m scripts.monitor --feed data/live.csv --follow --poll 5 --llm groq

Feed format: CSV with header  timestamp,tag,value   (see agents/feed.py).
Reports go to the report database; look at them with  python -m scripts.serve_reports
"""
import argparse
import time
from pathlib import Path

from agents.dispatcher import Dispatcher
from agents.env import load_env
from agents.feed import CsvTail, FeedParser, load_tag_map
from agents.historian import SqliteHistorian
from agents.live import LiveMonitor
from agents.llm_choice import CHOICES, make_llm
from agents.report_store import ReportStore
from agents.router import build_router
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
    ap.add_argument("--follow", action="store_true", help="keep watching for new rows")
    ap.add_argument("--poll", type=float, default=5.0, help="seconds between checks when following")
    args = ap.parse_args()
    load_env()

    llm, description = make_llm(args.llm)
    print(f"Using {description}")
    parser = FeedParser(tag_map=load_tag_map(args.tag_map) if args.tag_map else None)
    historian = SqliteHistorian(args.history)
    tail = CsvTail(args.feed, parser)
    store = ReportStore(args.db)
    with PriorityRunner(workers=4) as runner:
        dispatcher = Dispatcher(build_router(llm, historian), runner=runner, store=store)
        detector = Detector(load_rules(args.rules)) if args.rules else Detector()
        monitor = LiveMonitor(detector, dispatcher, historian)
        try:
            while True:
                for d in monitor.process(tail.poll()):
                    r = d.report
                    print(f"[{d.at:%Y-%m-%d %H:%M:%S}] {d.reason.upper()} -> {r.system}: {r.problem} @ {r.location}")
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
