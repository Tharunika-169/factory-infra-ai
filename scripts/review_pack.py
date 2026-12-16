"""Writes the two sheets to send to plant engineers for review (every number here is an EXAMPLE).

  python -m scripts.review_pack            # writes docs/review/rules_review.csv and runbooks_review.csv

rules_review.csv     one row per detector rule: where, what, the example limit, and EMPTY columns
                     for the engineer to fill in (confirmed limit, comment, name, date).
runbooks_review.csv  one row per runbook: title, likely causes, steps, and empty review columns.
Open the CSVs in Excel. When engineers return them, put the confirmed limits into
config/rules.json (python -m scripts.export_rules first) and fix the runbook .md files.
"""
import csv
import re
from pathlib import Path

from agents.rag import RunbookStore
from detector.rules import default_rules
from simulator.catalogue import load_catalogue
from simulator.factory import build_factory
from simulator.plant import SPECS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "review"


def rule_text(r) -> str:
    return {"high": f"value above {r.limit}", "low": f"value below {r.limit}",
            "rate": f"changes by more than {r.limit} within {r.window_s} s",
            "rise": f"rises by more than {r.limit} within {r.window_s} s (early warning)",
            "fall": f"falls by more than {r.limit} within {r.window_s} s (early warning)",
            "band": "outside the learned normal range for the hour",
            "flatline": f"value frozen for {r.window_s} s", "nodata": f"no readings for {r.window_s} s",
            "diff": f"differs from {r.other} by more than {r.limit}"}[r.kind]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    sensors = {s.sensor_id: s for s in build_factory()}
    scenarios = {c.id: c for c in load_catalogue()}
    owner = {s.sensor: s.id for s in SPECS}
    with open(OUT / "rules_review.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["system", "sensor_id", "location", "measures", "unit", "alarm when (EXAMPLE)",
                    "must persist (s)", "severity (EXAMPLE)", "catalogue scenario", "catalogue rule text (calibrate)",
                    "ENGINEER: confirmed limit", "ENGINEER: comment", "ENGINEER: name", "ENGINEER: date"])
        for r in sorted(default_rules(), key=lambda r: (sensors[r.sensor_id].system, r.sensor_id, r.kind)):
            s, sc = sensors[r.sensor_id], scenarios.get(owner.get(r.sensor_id, ""))
            w.writerow([s.system, r.sensor_id, s.location, s.metric, s.unit, rule_text(r), r.persist_s,
                        r.severity, sc.id if sc else "", sc.rule if sc else "", "", "", "", ""])
    rows = 0
    with open(OUT / "runbooks_review.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["system folder", "file", "title", "likely causes (EXAMPLE)", "steps (EXAMPLE)",
                    "ENGINEER: correct? (yes/no)", "ENGINEER: changes", "ENGINEER: name", "ENGINEER: date"])
        for folder in sorted((ROOT / "agents" / "runbooks").iterdir()):
            for book in RunbookStore.from_folder(folder).runbooks:
                causes = re.search(r"^Likely causes: (.+)$", book.text, re.M)
                steps = " ".join(re.findall(r"^\d+\. .+$", book.text, re.M))
                w.writerow([folder.name, book.source, book.title, causes.group(1) if causes else "", steps,
                            "", "", "", ""])
                rows += 1
    print(f"wrote {len(default_rules())} rules and {rows} runbooks to {OUT}")


if __name__ == "__main__":
    main()
