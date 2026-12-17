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
_AUDIT = """
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, who TEXT NOT NULL,
    action TEXT NOT NULL, report_id INTEGER, detail TEXT
)"""
_RUNS = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, kind TEXT NOT NULL,
    started_at TEXT NOT NULL, finished_at TEXT, readings INTEGER DEFAULT 0,
    alerts INTEGER DEFAULT 0, reports INTEGER DEFAULT 0, note TEXT DEFAULT ''
)"""
_JSON = ("steps", "runbooks", "warnings", "trace")


class ReportStore:
    def __init__(self, path: str = ":memory:"):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute(_SCHEMA)
            self._db.execute(_AUDIT)
            self._db.execute(_RUNS)
            if "trace" not in {r[1] for r in self._db.execute("PRAGMA table_info(reports)")}:
                self._db.execute("ALTER TABLE reports ADD COLUMN trace TEXT NOT NULL DEFAULT '[]'")   # older databases
            self._db.commit()

    def save(self, report: Report, reason: str = "initial", at: datetime | None = None) -> int:
        stamp = (at or datetime.now(timezone.utc)).isoformat()
        with self._lock:
            version = self._db.execute("SELECT COUNT(*) FROM reports WHERE incident_id=?",
                                       (report.incident_id,)).fetchone()[0] + 1
            cur = self._db.execute(
                "INSERT INTO reports (incident_id, version, created_at, reason, system, problem, location,"
                " root_cause, steps, evidence, runbooks, warnings, llm_ok, needs_approval, trace)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (report.incident_id, version, stamp, reason, report.system, report.problem, report.location,
                 report.root_cause, json.dumps(report.recommended_steps), report.evidence,
                 json.dumps(report.runbooks_used), json.dumps(report.warnings),
                 int(report.llm_ok), int(report.needs_approval), json.dumps(report.trace)))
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

    def log(self, who: str, action: str, report_id: int | None = None, detail: str = "") -> None:
        """Audit trail: who did what, and when (decisions, refused attempts, logins)."""
        with self._lock:
            self._db.execute("INSERT INTO audit (at, who, action, report_id, detail) VALUES (?,?,?,?,?)",
                             (datetime.now(timezone.utc).isoformat(), who, action, report_id, detail))
            self._db.commit()

    def audit(self, limit: int = 100, report_id: int | None = None) -> "list[dict]":
        sql, args = "SELECT * FROM audit", ()
        if report_id is not None:
            sql, args = sql + " WHERE report_id=?", (report_id,)
        with self._lock:
            rows = self._db.execute(sql + " ORDER BY id DESC LIMIT ?", args + (limit,)).fetchall()
        return [dict(r) for r in rows]

    def start_run(self, source: str, kind: str = "feed") -> int:
        """A 'run' = one batch of data being processed (a scenario, a file, one monitor cycle)."""
        with self._lock:
            cur = self._db.execute("INSERT INTO runs (source, kind, started_at) VALUES (?,?,?)",
                                   (source, kind, datetime.now(timezone.utc).isoformat()))
            self._db.commit()
            return cur.lastrowid

    def finish_run(self, run_id: int, readings: int, alerts: int, reports: int, note: str = "") -> None:
        with self._lock:
            self._db.execute("UPDATE runs SET finished_at=?, readings=?, alerts=?, reports=?, note=? WHERE id=?",
                             (datetime.now(timezone.utc).isoformat(), readings, alerts, reports, note, run_id))
            self._db.commit()

    def runs(self, limit: int = 50) -> "list[dict]":
        with self._lock:
            rows = self._db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def similar(self, system: str, location: str, limit: int = 3, exclude_incident: str = "") -> "list[dict]":
        """Past reports an engineer already DECIDED on, for the same system, newest first.
        Same location comes first. This is the plant's memory: the agent shows them to the LLM."""
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM reports WHERE system=? AND status != 'pending' AND incident_id != ?"
                " ORDER BY id DESC LIMIT 200", (system, exclude_incident)).fetchall()
        found = [_row(r) for r in rows]
        found.sort(key=lambda d: d["location"] != location)       # stable: newest first inside each group
        return found[:limit]

    def latest(self) -> "list[dict]":
        """Only the newest version of every incident (an incident gets a new version when an update arrives).
        This is what the dashboard and the report list show: one line per incident, never six."""
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM reports WHERE id IN (SELECT MAX(id) FROM reports GROUP BY incident_id) ORDER BY id DESC").fetchall()
        return [_row(r) for r in rows]

    def versions(self, incident_id: str) -> "list[dict]":
        with self._lock:
            rows = self._db.execute("SELECT * FROM reports WHERE incident_id=? ORDER BY id DESC", (incident_id,)).fetchall()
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
            if row["status"] == "superseded":
                raise ValueError(f"report {report_id} was covered by a later decision on the same incident")
            if row["status"] != "pending":
                raise ValueError(f"report {report_id} was already {row['status']}")
            stamp = datetime.now(timezone.utc).isoformat()
            self._db.execute("UPDATE reports SET status=?, decided_by=?, decided_at=?, note=? WHERE id=?",
                             (decision, by.strip(), stamp, note, report_id))
            # older, still-undecided versions of the SAME incident are covered by this decision
            self._db.execute("UPDATE reports SET status='superseded', decided_by=?, decided_at=?, note=? "
                             "WHERE incident_id=(SELECT incident_id FROM reports WHERE id=?) AND id<? AND status='pending'",
                             (by.strip(), stamp, f"covered by the decision on report {report_id}", report_id, report_id))
            self._db.commit()


def _row(row: sqlite3.Row) -> dict:
    d = dict(row)
    for k in _JSON:
        d[k] = json.loads(d[k])
    d["llm_ok"], d["needs_approval"] = bool(d["llm_ok"]), bool(d["needs_approval"])
    return d
