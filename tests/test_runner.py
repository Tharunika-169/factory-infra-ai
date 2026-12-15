import threading
import time
from datetime import timedelta

import pytest

from agents.dispatcher import Dispatcher
from agents.report import Report
from agents.router import Router
from agents.runner import PriorityRunner
from tests.test_dispatcher import StubAgent, T0, alert, at


def test_jobs_run_and_return_results():
    with PriorityRunner(workers=2) as r:
        futures = [r.submit(lambda i=i: i * 2) for i in range(5)]
        assert [f.result(timeout=2) for f in futures] == [0, 2, 4, 6, 8]


def test_a_failing_job_does_not_kill_the_worker():
    with PriorityRunner(workers=1) as r:
        bad = r.submit(lambda: 1 / 0)
        good = r.submit(lambda: "still alive")
        assert isinstance(bad.exception(timeout=2), ZeroDivisionError)
        assert good.result(timeout=2) == "still alive"


def test_jobs_really_run_at_the_same_time():
    barrier = threading.Barrier(3, timeout=2)      # all three must be inside at once, or this raises
    with PriorityRunner(workers=3) as r:
        futures = [r.submit(lambda: barrier.wait() >= 0) for _ in range(3)]
        assert all(f.result(timeout=3) for f in futures)


def test_critical_jobs_jump_the_queue():
    order, release = [], threading.Event()
    with PriorityRunner(workers=1) as r:
        r.submit(lambda: release.wait(2))                    # keeps the only worker busy
        time.sleep(0.05)
        a = r.submit(lambda: order.append("normal 1"))
        b = r.submit(lambda: order.append("normal 2"))
        c = r.submit(lambda: order.append("CRITICAL"), critical=True)
        release.set()
        for f in (a, b, c):
            f.result(timeout=2)
    assert order == ["CRITICAL", "normal 1", "normal 2"]


def test_a_running_job_is_not_interrupted_by_a_critical_one():
    order, release = [], threading.Event()
    with PriorityRunner(workers=1) as r:
        first = r.submit(lambda: (release.wait(2), order.append("slow normal")))
        time.sleep(0.05)
        crit = r.submit(lambda: order.append("critical"), critical=True)
        release.set()
        first.result(timeout=2); crit.result(timeout=2)
    assert order == ["slow normal", "critical"]


# ---------- dispatcher + runner ----------

class SlowAgent(StubAgent):
    def __init__(self, system, gate):
        super().__init__(system)
        self.gate = gate

    def investigate(self, incident):
        self.gate.wait(2)
        return super().investigate(incident)


def test_dispatcher_does_not_wait_for_the_agent_when_it_has_a_runner():
    gate = threading.Event()
    with PriorityRunner(workers=2) as runner:
        d = Dispatcher(Router({"water": SlowAgent("water", gate)}), runner=runner)
        out = d.feed(at(0), [alert(at(0), severity="critical")])    # returns at once
        assert out[0].reason == "critical" and not out[0].done      # agent still thinking
        gate.set()
        assert isinstance(out[0].report, Report) and out[0].done


def test_two_systems_are_investigated_in_parallel():
    barrier = threading.Barrier(2, timeout=2)

    class MeetingAgent(StubAgent):
        def investigate(self, incident):
            barrier.wait()                       # only passes if the OTHER agent is running too
            return super().investigate(incident)

    with PriorityRunner(workers=2) as runner:
        d = Dispatcher(Router({"water": MeetingAgent("water"), "electricity": MeetingAgent("electricity")}),
                       runner=runner)
        d.feed(at(0), [alert(at(0), "water"), alert(at(0), "electricity", sensor="E1")])
        out = d.tick(at(300))            # power incidents wait for the cross-system window first
        assert sorted(x.report.system for x in out) == ["electricity", "water"]
