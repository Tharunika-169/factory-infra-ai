"""Runs the whole live chain over a stream of readings:

    readings -> detector -> dispatcher (critical now / others after a short wait) -> agent -> Report
"""
from typing import Iterable

from agents.dispatcher import Dispatch, Dispatcher
from detector.detector import Detector
from simulator.models import Reading
from simulator.player import replay


def run_live(readings: Iterable[Reading], detector: Detector, dispatcher: Dispatcher) -> list[Dispatch]:
    out, last = [], None
    for ts, group in replay(readings):
        out += dispatcher.feed(ts, detector.update(ts, group))
        out += dispatcher.tick(ts)
        last = ts
    if last is not None:
        out += dispatcher.flush(last)
    return out
