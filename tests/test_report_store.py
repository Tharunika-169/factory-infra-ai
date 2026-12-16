import threading
import urllib.parse
import urllib.request

import pytest

from agents.data_source import ListDataSource
from agents.dispatcher import Dispatcher
from agents.llm import FakeLLM
from agents.pipeline import run_live
from agents.report import Report
from agents.report_store import ReportStore
from agents.report_view import render_page
from agents.router import build_router
from detector.detector import Detector
from scripts.serve_reports import make_server
from simulator.scenarios import run_scenario
from tests.fakes import diagnose_generic


def report(incident="INC-1", problem="Flow stopped", **kw):
    return Report(incident, "water", problem, "Line 3 - between P2 and P3", "blocked strainer",
                  ("check valve", "clean strainer"), "P3 -3.4", ("Water line blockage",), **kw)


def test_a_saved_report_comes_back_intact():
    store = ReportStore()
    rid = store.save(report(warnings=("check this",)), reason="initial")
    r = store.get(rid)
    assert r["problem"] == "Flow stopped" and r["steps"] == ["check valve", "clean strainer"]
    assert r["runbooks"] == ["Water line blockage"] and r["warnings"] == ["check this"]
    assert r["status"] == "pending" and r["llm_ok"] is True and r["version"] == 1


def test_an_update_is_a_new_version_of_the_same_incident():
    store = ReportStore()
    store.save(report(), "initial"); store.save(report(), "update")
    assert [r["version"] for r in store.list()] == [2, 1]


def test_reports_survive_a_restart(tmp_path):
    path = str(tmp_path / "r.db")
    ReportStore(path).save(report())
    assert len(ReportStore(path).list()) == 1


def test_the_engineer_can_approve_once_and_the_decision_is_recorded():
    store = ReportStore()
    rid = store.save(report())
    store.decide(rid, "approved", "Asha", "go ahead")
    r = store.get(rid)
    assert (r["status"], r["decided_by"], r["note"]) == ("approved", "Asha", "go ahead") and r["decided_at"]
    with pytest.raises(ValueError):
        store.decide(rid, "rejected", "Ben")                 # cannot change a decision
    assert store.list(status="pending") == [] and len(store.list(status="approved")) == 1


def test_bad_decisions_are_refused():
    store = ReportStore()
    rid = store.save(report())
    with pytest.raises(ValueError): store.decide(rid, "maybe", "Asha")
    with pytest.raises(ValueError): store.decide(rid, "approved", "  ")
    with pytest.raises(KeyError): store.decide(999, "approved", "Asha")
    assert store.get(rid)["status"] == "pending"


def test_dispatcher_saves_every_report():
    run = run_scenario("PWR-01", seed=0)
    store = ReportStore()
    router = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings))
    out = run_live(run.readings, Detector(), Dispatcher(router, store=store))
    assert [r["reason"] for r in reversed(store.list())] == [d.reason for d in out] == ["initial", "update"]
    assert {r["incident_id"] for r in store.list()} == {out[0].report.incident_id}


# ---------- the page ----------

def test_page_escapes_everything_so_a_report_cannot_inject_html():
    store = ReportStore()
    store.save(report(problem="<script>alert(1)</script>"))
    page = render_page(store.list())
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page


def test_page_shows_buttons_only_for_pending_reports():
    store = ReportStore()
    a, b = store.save(report("A")), store.save(report("B"))
    store.decide(a, "approved", "Asha")
    page = render_page(store.list())
    assert page.count("Approve</button>") == 1 and "approved" in page and "Asha" in page


def test_page_flags_an_llm_that_was_unavailable():
    store = ReportStore()
    store.save(report(llm_ok=False))
    assert "LLM unavailable" in render_page(store.list())


def test_web_server_lists_reports_and_takes_a_decision():
    store = ReportStore()
    rid = store.save(report(problem="Pump tripped"))
    server = make_server(store, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        assert "Pump tripped" in urllib.request.urlopen(base + "/reports").read().decode()
        data = urllib.parse.urlencode({"id": rid, "decision": "approved", "by": "Asha"}).encode()
        urllib.request.urlopen(urllib.request.Request(base + "/decide", data=data))
        assert store.get(rid)["status"] == "approved"
        with pytest.raises(urllib.error.HTTPError):          # a second decision is refused
            urllib.request.urlopen(urllib.request.Request(base + "/decide", data=data))
    finally:
        server.shutdown()


# ---------- the LLM disagrees with the code ----------

def test_report_uses_the_codes_location_and_warns_when_the_llm_disagrees():
    run = run_scenario("WTR-01", seed=0)
    wrong = ('{"problem": "p", "location": "Line 9 - near the pump", "root_cause": "c", "recommended_steps": ["s"]}')
    router = build_router(FakeLLM(wrong), ListDataSource(run.readings))
    from detector.detector import detect
    r = router.handle(detect(run.readings))[0]
    assert r.location == run.truth.location                       # code wins
    assert len(r.warnings) == 1 and "Line 9 - near the pump" in r.warnings[0]


def test_no_warning_when_the_llm_agrees():
    run = run_scenario("WTR-01", seed=0)
    from detector.detector import detect
    r = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings)).handle(detect(run.readings))[0]
    assert r.warnings == ()
