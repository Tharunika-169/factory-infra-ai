"""Plays readings back like a live feed: one moment at a time, in time order.

Later, a real sensor feed will expose the same interface, so the detector
never needs to know whether data is simulated or real.
"""
import time
from itertools import groupby
from typing import Iterable, Iterator

from simulator.models import Reading


def replay(readings: Iterable[Reading], speed: float | None = None
           ) -> Iterator[tuple]:
    """Yield (timestamp, [readings at that moment]).

    speed=None  -> as fast as possible (use in tests)
    speed=60    -> 60x real time (1 simulated minute per real second)
    """
    previous = None
    for ts, group in groupby(readings, key=lambda r: r.timestamp):
        if speed and previous is not None:
            time.sleep((ts - previous).total_seconds() / speed)
        previous = ts
        yield ts, list(group)
