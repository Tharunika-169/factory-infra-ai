"""A historian the agents can read from: readings are kept in SQLite, so a long-running
monitor does not hold days of data in memory and the data survives a restart.

Same interface as ListDataSource: window(sensor_id, start, end) -> values.
"""
import sqlite3
import threading
from datetime import datetime, timedelta
from typing import Iterable

from simulator.models import Reading


class SqliteHistorian:
    def __init__(self, path: str = ":memory:", keep_days: float | None = 7):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self.keep = timedelta(days=keep_days) if keep_days else None
        with self._lock:
            self._db.execute("CREATE TABLE IF NOT EXISTS readings (sensor_id TEXT NOT NULL, ts TEXT NOT NULL, "
                             "value REAL NOT NULL, PRIMARY KEY (sensor_id, ts))")
            self._db.commit()

    def append(self, readings: Iterable[Reading]) -> None:
        rows = [(r.sensor_id, r.timestamp.isoformat(), r.value) for r in readings]
        if not rows:
            return
        with self._lock:
            self._db.executemany("INSERT OR REPLACE INTO readings VALUES (?,?,?)", rows)
            if self.keep:
                newest = max(r[1] for r in rows)
                cutoff = (datetime.fromisoformat(newest) - self.keep).isoformat()
                self._db.execute("DELETE FROM readings WHERE ts < ?", (cutoff,))
            self._db.commit()

    def window(self, sensor_id: str, start: datetime, end: datetime) -> list[float]:
        with self._lock:
            rows = self._db.execute("SELECT value FROM readings WHERE sensor_id=? AND ts>=? AND ts<=? ORDER BY ts",
                                    (sensor_id, start.isoformat(), end.isoformat())).fetchall()
        return [r[0] for r in rows]
