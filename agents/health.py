"""Health of the always-on monitor, so a silent failure is noticed.

The monitor calls beat() after every loop, error() when something went wrong, and writes the snapshot to
a JSON file (data/health.json) that the report page serves at /health. `stalled()` says the feed has
been silent too long (no new readings) - the plant data may have stopped, and a quiet system looks fine.
"""
import json
from datetime import datetime, timezone
from pathlib import Path


class Health:
    def __init__(self, stale_after_s: float = 600.0):
        self.stale_after_s = stale_after_s
        self.started = datetime.now(timezone.utc)
        self.loops = 0
        self.readings = 0
        self.errors = 0
        self.last_error = ""
        self.last_data_at: datetime | None = None     # wall-clock time we last saw NEW readings
        self.last_beat_at: datetime | None = None

    def beat(self, new_readings: int, now: datetime | None = None) -> None:
        now = now or datetime.now(timezone.utc)
        self.loops += 1
        self.last_beat_at = now
        if new_readings:
            self.readings += new_readings
            self.last_data_at = now

    def error(self, err: Exception) -> None:
        self.errors += 1
        self.last_error = f"{type(err).__name__}: {err}"

    def stalled(self, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        reference = self.last_data_at or self.started
        return (now - reference).total_seconds() > self.stale_after_s

    def snapshot(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        iso = lambda t: t.isoformat() if t else None
        return {"status": "stalled" if self.stalled(now) else ("degraded" if self.last_error else "ok"),
                "loops": self.loops, "readings": self.readings, "errors": self.errors,
                "last_error": self.last_error, "last_data_at": iso(self.last_data_at),
                "last_beat_at": iso(self.last_beat_at), "started": iso(self.started)}

    def write(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.snapshot()))
        tmp.replace(p)                                 # atomic: a reader never sees half a file
