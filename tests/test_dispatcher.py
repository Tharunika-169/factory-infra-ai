from datetime import datetime, timedelta

import pytest

from agents.data_source import ListDataSource
from agents.dispatcher import Dispatcher
from agents.llm import FakeLLM
from agents.pipeline import run_live
from agents.report import Report
from agents.router import Router, build_router
from detector.alert import Alert
from detector.detector import Detector, detect
from simulator.scenarios import SCENARIOS, run_normal, run_scenario
from tests.expectations import EXPECTED
from tests.fakes import diagnose_generic

T0 = datetime(2026, 1, 5, 9, 0, 0)


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def alert(ts, system="water", severity="high", sensor="S1", rule="low"):
    return Alert(f"A-{sensor}-{rule}", ts, ts, system, sensor, "Somewhere", "pressure", "bar",
                 rule, 1.0, 2.0, "msg", severity)


class StubAgent:
    """Records every incident it is asked to look at."""
    def __init__(self, system):
        self.system, self.seen = system, []

    def investigate(self, incident):
        self.seen.append(incident)
        return Report(incident.incident_id, self.system, "p", "l", "c", ("s",), "e", ())


def make(wait_s=180):
    agents = {"water": StubAgent("water"), "electricity": StubAgent("electricity")}
    return Dispatcher(Router(agents), wait_s=wait_s), agents


# ---------- the rule: critical now, the rest after a wait ----------

def test_critical_alert_goes_to_the_agent_immediately():
    d, agents = make()
    out = d.feed(at(0), [alert(at(0), severity="critical")])
    assert [x.reason for x in out] == ["critical"] and len(agents["water"].seen) == 1


def test_normal_alert_waits_for_the_collection_window():
    d, agents = make(wait_s=180)
    assert d.feed(at(0), [alert(at(0))]) == []
    assert d.tick(at(179)) == [] and agents["water"].seen == []
    out = d.tick(at(180))
    assert [x.reason for x in out] == ["initial"] and len(agents["water"].seen) == 1


def test_alerts_arriving_during_the_wait_go_to_the_agent_together():
    d, agents = make(wait_s=180)
    d.feed(at(20), [alert(at(20), sensor="A"), alert(at(20), sensor="B")])
    d.feed(at(120), [alert(at(120), sensor="A", rule="high")])
    d.tick(at(200))
    assert len(agents["water"].seen) == 1                 # one agent run...
    assert len(agents["water"].seen[0].alerts) == 3       # ...with all three alerts


def test_each_system_has_its_own_timer_and_agent():
    d, agents = make()
    d.feed(at(0), [alert(at(0), "water"), alert(at(0), "electricity", sensor="E1")])
    d.tick(at(180))                      # a power incident holds things back while it might be spreading
    assert agents["water"].seen == [] and agents["electricity"].seen == []
    d.tick(at(300))
    assert len(agents["water"].seen) == 1 and len(agents["electricity"].seen) == 1


def test_a_critical_alert_in_one_system_does_not_rush_the_other():
    d, agents = make()
    d.feed(at(0), [alert(at(0), "water"), alert(at(0), "electricity", severity="critical", sensor="E1")])
    assert len(agents["electricity"].seen) == 1 and agents["water"].seen == []


# ---------- updates ----------

def test_late_alerts_on_a_reported_incident_send_an_update_with_the_same_id():
    d, agents = make(wait_s=180)
    d.feed(at(0), [alert(at(0))])
    first = d.tick(at(180))[0]
    d.feed(at(600), [alert(at(600), sensor="B")])        # same problem, new alert
    update = d.tick(at(780))[0]
    assert update.reason == "update"
    assert update.report.incident_id == first.report.incident_id
    assert len(agents["water"].seen[1].alerts) == 2


def test_nothing_new_means_no_second_run():
    d, agents = make()
    d.feed(at(0), [alert(at(0))]); d.tick(at(180))
    assert d.tick(at(400)) == [] and d.flush(at(500)) == []
    assert len(agents["water"].seen) == 1


def test_critical_then_normal_alerts_give_an_immediate_report_then_an_update():
    d, agents = make(wait_s=180)
    assert d.feed(at(0), [alert(at(0), severity="critical")])[0].reason == "critical"
    d.feed(at(60), [alert(at(60), sensor="B")])
    update = d.tick(at(240))[0]
    assert update.reason == "update" and len(agents["water"].seen[1].alerts) == 2


def test_a_long_quiet_gap_starts_a_new_incident():
    d, _ = make()
    d.feed(at(0), [alert(at(0))]); first = d.tick(at(180))[0]
    d.feed(at(7200), [alert(at(7200))]); second = d.tick(at(7380))[0]
    assert second.reason == "initial" and second.report.incident_id != first.report.incident_id


def test_flush_sends_whatever_is_still_waiting():
    d, agents = make()
    d.feed(at(0), [alert(at(0))])
    assert [x.reason for x in d.flush(at(5))] == ["initial"] and len(agents["water"].seen) == 1


# ---------- the whole live chain on simulated data ----------

def live(run, wait_s=180):
    router = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings))
    return run_live(run.readings, Detector(), Dispatcher(router, wait_s=wait_s))


def test_only_the_oven_overheating_rules_are_critical():
    alerts = detect(run_scenario("TMP-01", seed=0).readings) + detect(run_scenario("WTR-01", seed=0).readings)
    assert {a.sensor_id: a.severity for a in alerts if a.sensor_id.startswith("TMP")} == {"TMP-OVEN-Z2": "critical"}
    assert {a.severity for a in alerts if a.system == "water"} == {"high"}


def test_critical_oven_fault_is_reported_the_moment_it_is_detected():
    run = run_scenario("TMP-01", seed=0)
    out = live(run)
    alert_time = min(a.raised_at for a in detect(run.readings))
    # the early-warning (rise) alert is reported at once; when the 195 C limit is really crossed a second,
    # escalating critical report for the SAME incident follows
    assert [d.reason for d in out] == ["critical", "critical"] and out[0].at == alert_time
    assert out[0].report.incident_id == out[1].report.incident_id and out[1].at > out[0].at


def test_water_blockage_waits_then_gives_one_report_with_all_alerts():
    run = run_scenario("WTR-01", seed=0)
    out = live(run)
    first_alert = min(a.raised_at for a in detect(run.readings))
    assert len(out) == 1 and out[0].reason == "initial"
    assert out[0].at == first_alert + timedelta(seconds=180)
    assert "Alerts (10)" in out[0].report.evidence             # saw the late alerts too
    assert out[0].report.location == run.truth.location


@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS))
def test_live_chain_ends_with_the_correct_report_for_every_scenario(scenario_id):
    run = run_scenario(scenario_id, seed=0)
    out = live(run)
    if run.truth.system != "cross-system":
        assert out and len({d.report.incident_id for d in out}) == 1  # one incident, maybe updated
    assert out
    final = out[-1].report
    runbook, cause_word = EXPECTED[scenario_id]
    assert final.location == run.truth.location and final.system == run.truth.system
    assert final.runbooks_used[0] == runbook and cause_word in final.root_cause.lower()


def test_power_spike_gets_an_initial_report_and_an_update_when_it_ends():
    out = live(run_scenario("PWR-01", seed=0))
    assert [d.reason for d in out] == ["initial", "update"]


def test_a_normal_day_gives_nothing_live():
    assert live(run_normal(seed=0, duration_s=6 * 3600)) == []
