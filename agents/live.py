"""The always-on monitor: new readings in, reports out.

    feed (CSV tail / any source) -> parser (drops bad rows) -> historian (agents read it)
                                 -> detector -> dispatcher -> agents -> report store

Everything is driven by the DATA's timestamps (not the wall clock), so the same code runs on a
replayed file, a live feed, or a test. `finish()` sends whatever is still waiting.
"""
from datetime import datetime
from itertools import groupby

from agents.dispatcher import Dispatch, Dispatcher
from agents.historian import SqliteHistorian
from detector.detector import Detector
from simulator.models import Reading


class LiveMonitor:
    def __init__(self, detector: Detector, dispatcher: Dispatcher, historian: SqliteHistorian):
        self.detector, self.dispatcher, self.historian = detector, dispatcher, historian
        self.dispatches: list[Dispatch] = []
        self.last_ts: datetime | None = None

    def process(self, readings: list[Reading]) -> list[Dispatch]:
        """Handle a batch of NEW readings (any number of moments, in time order)."""
        self.historian.append(readings)           # first: agents must be able to read what the detector saw
        new = []
        for ts, group in groupby(sorted(readings, key=lambda r: (r.timestamp, r.sensor_id)),
                                 key=lambda r: r.timestamp):
            moment = list(group)
            new += self.dispatcher.feed(ts, self.detector.update(ts, moment))
            new += self.dispatcher.tick(ts)
            self.last_ts = ts
        self.dispatches += new
        return new

    def finish(self) -> list[Dispatch]:
        if self.last_ts is None:
            return []
        new = self.dispatcher.flush(self.last_ts)
        self.dispatches += new
        return new
