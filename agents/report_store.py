"""ReportStore: saves every report so it survives the program, and records the engineer's decision.

SQLite from the standard library, a single file (or ':memory:' for tests).
An UPDATE to an incident is saved as a new version of the same incident id.
"""
import json
import sqlite3
import threading
from datetime import datetime, timezone

from agents.report import Report

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL, version INTEGER NOT NULL,
    created_at TEXT NOT NULL, reason TEXT NOT NULL,
    system TEXT, problem TEXT, location TEXT, root_cause TEXT,
    steps TEXT, evidence TEXT, runbooks TEXT, warnings TEXT,
    llm_ok INTEGER, needs_approval INTEGER,
    status TEXT NOT NULL DEFAULT 'pending',
    decided_by TEXT, decided_at TEXT, note TEXT
)"""
_JSON = ("steps", "runbooks", "warnings")


class ReportStore:
    def __init__(self, path: str = ":memory:"):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute(_SCHEMA)
            self._db.commit()

    def save(self, report: Report, reason: str = "initial", at: datetime | None = None) -> int:
        stamp = (at or datetime.now(timezone.utc)).isoformat()
        with self._lock:
            version = self._db.execute("SELECT COUNT(*) FROM reports WHERE incident_id=?",
                                       (report.incident_id,)).fetchone()[0] + 1
            cur = self._db.execute(
                "INSERT INTO reports (incident_id, version, created_at, reason, system, problem, location,"
                " root_cause, steps, evidence, runbooks, warnings, llm_ok, needs_approval)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (report.incident_id, version, stamp, reason, report.system, report.problem, report.location,
                 report.root_cause, json.dumps(report.recommended_steps), report.evidence,
                 json.dumps(report.runbooks_used), json.dumps(report.warnings),
                 int(report.llm_ok), int(report.needs_approval)))
            self._db.commit()
            return cur.lastrowid

    def get(self, report_id: int) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
        return _row(row) if row else None

    def list(self, status: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM reports", ()
        if status:
            sql, args = sql + " WHERE status=?", (status,)
        with self._lock:
            rows = self._db.execute(sql + " ORDER BY id DESC", args).fetchall()
        return [_row(r) for r in rows]

    def decide(self, report_id: int, decision: str, by: str, note: str = "") -> None:
        """The engineer approves or rejects. A decision can be made once."""
        if decision not in ("approved", "rejected"):
            raise ValueError("decision must be 'approved' or 'rejected'")
        if not by.strip():
            raise ValueError("say who is deciding")
        with self._lock:
            row = self._db.execute("SELECT status FROM reports WHERE id=?", (report_id,)).fetchone()
            if row is None:
                raise KeyError(f"no report {report_id}")
            if row["status"] != "pending":
                raise ValueError(f"report {report_id} was already {row['status']}")
            self._db.execute("UPDATE reports SET status=?, decided_by=?, decided_at=?, note=? WHERE id=?",
                             (decision, by.strip(), datetime.now(timezone.utc).isoformat(), note, report_id))
            self._db.commit()


def _row(row: sqlite3.Row) -> dict:
    d = dict(row)
    for k in _JSON:
        d[k] = json.loads(d[k])
    d["llm_ok"], d["needs_approval"] = bool(d["llm_ok"]), bool(d["needs_approval"])
    return d
