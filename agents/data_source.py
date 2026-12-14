"""Where an agent fetches 'live' data from.

The agent only knows this interface. Today it is backed by simulated readings;
at M6 a real historian/database class with the same method replaces it.
"""
from bisect import bisect_left, bisect_right
from datetime import datetime
from typing import Iterable, Protocol

from simulator.models import Reading


class DataSource(Protocol):
    def window(self, sensor_id: str, start: datetime, end: datetime) -> list[float]:
        """Values of one sensor with start <= timestamp <= end, in time order."""


class ListDataSource:
    def __init__(self, readings: Iterable[Reading]):
        self._times: dict[str, list[datetime]] = {}
        self._values: dict[str, list[float]] = {}
        for r in sorted(readings, key=lambda r: r.timestamp):
            self._times.setdefault(r.sensor_id, []).append(r.timestamp)
            self._values.setdefault(r.sensor_id, []).append(r.value)

    def window(self, sensor_id: str, start: datetime, end: datetime) -> list[float]:
        times = self._times.get(sensor_id, [])
        lo, hi = bisect_left(times, start), bisect_right(times, end)
        return self._values.get(sensor_id, [])[lo:hi]
