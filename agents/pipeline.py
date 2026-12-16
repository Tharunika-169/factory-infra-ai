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


def run_recorded(store, source: str, readings, detector: Detector, dispatcher: Dispatcher,
                 kind: str = "scenario") -> list[Dispatch]:
    """run_live() + a line in the dashboard's run list: what was processed and what it found."""
    readings = list(readings)
    run_id = store.start_run(source, kind)
    before = detector.alerts_raised
    try:
        dispatches = run_live(readings, detector, dispatcher)
        for d in dispatches:
            d.report                                  # wait until every agent has finished
    except Exception as err:
        store.finish_run(run_id, len(readings), detector.alerts_raised - before, 0, f"failed: {type(err).__name__}: {err}")
        raise
    store.finish_run(run_id, len(readings), detector.alerts_raised - before, len(dispatches))
    return dispatches
