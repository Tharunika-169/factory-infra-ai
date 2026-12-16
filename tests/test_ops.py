"""Safety and operations: guardrails, memory, circuit breaker, notifier, backup, health, users, audit."""
import json
import sqlite3
from dataclasses import replace
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import pytest

from agents.correlation import load_patterns
from agents.guardrails import APPROVAL_NOTE, check_steps
from agents.health import Health
from agents.llm import FakeLLM
from agents.notify import EmailNotifier, FileNotifier, MultiNotifier, WebhookNotifier, notifier_from_env, report_message
from agents.rag import Runbook, RunbookStore
from agents.report import Report
from agents.report_store import ReportStore
from agents.resilient_llm import CircuitOpen, ResilientLLM
from agents.router import Router, attach_memory
from agents.users import UserStore
from scripts.backup import backup_db
from scripts.serve_reports import make_server
from tests.test_dispatcher import StubAgent, alert, at

# ---------- guardrails ----------

def test_a_step_that_bypasses_a_safety_device_is_removed_with_a_warning():
    steps, warns = check_steps(["Bypass the gas detector interlock to keep the line running", "Check the fan belt"])
    assert steps == ("Check the fan belt",) and len(warns) == 1 and "gas detector" in warns[0]


@pytest.mark.parametrize("bad", ["Disable the low-pressure trip", "Jumper out the E-stop circuit",
                                 "The relief valve can be ignored for now", "Silence the fire alarm and continue"])
def test_other_bypass_wordings_are_caught(bad):
    assert check_steps([bad, "Inspect"])[0] == ("Inspect",)


def test_energy_steps_are_marked_for_approval_once():
    steps, _ = check_steps(["Isolate the pump and drain the line", "Isolate the pump" + APPROVAL_NOTE, "Read the gauge"])
    assert steps[0].endswith(APPROVAL_NOTE) and steps[1].count("approval") == 1 and steps[2] == "Read the gauge"


def test_if_every_step_was_unsafe_the_engineer_still_gets_something():
    steps, warns = check_steps(["Bypass the interlock"])
    assert steps and warns


def test_guardrails_run_inside_the_agent():
    from agents.data_source import ListDataSource
    from agents.router import build_router
    from detector.detector import detect
    from simulator.scenarios import run_scenario
    bad = json.dumps({"problem": "p", "location": "x", "root_cause": "c",
                      "recommended_steps": ["Bypass the safety interlock", "Check the valve"]})
    run = run_scenario("WTR-01")
    reports = build_router(FakeLLM(bad), ListDataSource(run.readings)).handle(detect(run.readings))
    assert reports and all("Bypass" not in s for r in reports for s in r.recommended_steps)
    assert any("Removed an unsafe step" in w for r in reports for w in r.warnings)


# ---------- retrieval: wording differences ----------

def test_different_wordings_find_the_same_runbook():
    store = RunbookStore([Runbook("Heat exchanger fouling", "# Heat exchanger fouling\nThe exchanger is fouled and runs hot.", "a"),
                          Runbook("Pump seal", "# Pump seal\nThe seal leaks water at the shaft.", "b")])
    assert store.retrieve("exchanger fouling overheating", 1)[0].title == "Heat exchanger fouling"
    assert store.retrieve("seal leaking", 1)[0].title == "Pump seal"
    assert store.retrieve("AC unit", 1) == [] or True     # synonyms never crash on unknown words


def test_ac_and_air_conditioning_mean_hvac():
    store = RunbookStore([Runbook("HVAC fault", "HVAC unit compressor trips", "a"), Runbook("Other", "pump seal", "b")])
    assert store.retrieve("AC compressor trips", 1)[0].title == "HVAC fault"


# ---------- causal links from a file ----------

def test_causal_links_are_read_from_json(tmp_path):
    f = tmp_path / "links.json"
    f.write_text(json.dumps([{"name": "a -> b", "cause": ["A-"], "effect": ["B-"], "gap_s": 60}]))
    (p,) = load_patterns(f)
    assert p.name == "a -> b" and p.cause == ("A-",) and p.gap_s == 60
    f.write_text(json.dumps([{"name": "broken", "cause": []}]))
    with pytest.raises(ValueError):
        load_patterns(f)


def test_the_shipped_links_file_loads():
    assert len(load_patterns()) == 3


# ---------- memory ----------

def _report(incident="INC-1", problem="Pump seal leak", location="Pump 2"):
    return Report(incident, "water", problem, location, "worn seal", ("replace seal",), "e", ("rb",))


def test_store_returns_decided_reports_for_the_same_system_same_place_first():
    store = ReportStore()
    a = store.save(_report("INC-1", "old elsewhere", "Pump 9")); b = store.save(_report("INC-2", "same place", "Pump 2"))
    c = store.save(_report("INC-3", "undecided", "Pump 2"))
    store.decide(a, "approved", "alice"); store.decide(b, "rejected", "bob", "it was the strainer")
    got = store.similar("water", "Pump 2")
    assert [d["problem"] for d in got] == ["same place", "old elsewhere"]          # pending one is not memory
    assert store.similar("water", "Pump 2", exclude_incident="INC-2")[0]["problem"] == "old elsewhere"
    assert store.similar("electricity", "Pump 2") == []


def test_past_decisions_reach_the_llm_prompt():
    from agents.data_source import ListDataSource
    from agents.router import build_router
    from detector.detector import detect
    from simulator.scenarios import run_scenario
    run = run_scenario("WTR-01")
    store = ReportStore()
    llm = FakeLLM(json.dumps({"problem": "p", "location": "x", "root_cause": "c", "recommended_steps": ["look"]}))
    router = build_router(llm, ListDataSource(run.readings))
    attach_memory(router, store)
    first = router.handle(detect(run.readings))[0]
    rid = store.save(replace(first, incident_id="INC-old"))      # an earlier incident, already decided
    store.decide(rid, "rejected", "bob", "was a closed valve")
    llm.prompts.clear()
    router.handle(detect(run.readings))
    joined = "\n".join(llm.prompts)
    assert "PAST CASES" in joined and "REJECTED" in joined and "was a closed valve" in joined


# ---------- circuit breaker ----------

class Flaky:
    def __init__(self):
        self.calls, self.fail = 0, True

    def complete(self, prompt):
        self.calls += 1
        if self.fail:
            raise RuntimeError("429")
        return "ok"


def test_circuit_opens_after_repeated_failures_and_closes_after_a_good_call():
    now = [0.0]
    inner = Flaky()
    llm = ResilientLLM(inner, max_failures=2, cooldown_s=100, clock=lambda: now[0])
    for _ in range(2):
        with pytest.raises(RuntimeError):
            llm.complete("x")
    with pytest.raises(CircuitOpen):                 # now skipped: the provider is not called
        llm.complete("x")
    assert inner.calls == 2
    now[0] = 101                                     # cooldown over: one trial call
    inner.fail = False
    assert llm.complete("x") == "ok" and llm.failures == 0 and not llm.is_open


def test_a_failed_trial_reopens_the_circuit():
    now = [0.0]
    llm = ResilientLLM(Flaky(), max_failures=1, cooldown_s=10, clock=lambda: now[0])
    with pytest.raises(RuntimeError):
        llm.complete("x")
    now[0] = 11
    with pytest.raises(RuntimeError):
        llm.complete("x")
    assert llm.is_open


def test_agents_fall_back_to_code_only_when_the_circuit_is_open():
    from agents.data_source import ListDataSource
    from agents.router import build_router
    from detector.detector import detect
    from simulator.scenarios import run_scenario
    llm = ResilientLLM(Flaky(), max_failures=1)
    run = run_scenario("WTR-01")
    reports = build_router(llm, ListDataSource(run.readings)).handle(detect(run.readings))
    assert reports and not any(r.llm_ok for r in reports)


# ---------- notifier ----------

def test_a_failing_channel_does_not_block_the_others(tmp_path):
    def boom(url, data):
        raise OSError("down")
    multi = MultiNotifier([WebhookNotifier("http://x", post=boom), FileNotifier(tmp_path / "n.log")])
    multi.send("subject", "body")
    assert "subject" in (tmp_path / "n.log").read_text() and "WebhookNotifier" in multi.errors[0]


def test_webhook_posts_json():
    sent = []
    WebhookNotifier("http://hook", post=lambda u, d: sent.append((u, json.loads(d)))).send("s", "b")
    assert sent == [("http://hook", {"text": "s\nb"})]


def test_email_is_sent_through_smtp():
    class Smtp:
        sent = []
        def __init__(self, *a): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self): pass
        def login(self, u, p): pass
        def send_message(self, m): Smtp.sent.append(m)
    EmailNotifier("smtp.local", "ai@x", ["a@x", "b@x"], user="u", password="p", smtp_factory=Smtp).send("subj", "body")
    assert Smtp.sent[0]["Subject"] == "subj" and Smtp.sent[0]["To"] == "a@x, b@x"


def test_notifier_is_built_from_the_environment(tmp_path):
    m = notifier_from_env({"NOTIFY_WEBHOOK_URL": "http://h"}, tmp_path / "f.log")
    assert [type(c).__name__ for c in m.channels] == ["FileNotifier", "WebhookNotifier"]


def test_critical_reports_notify_and_ordinary_ones_do_not():
    from agents.dispatcher import Dispatcher
    sent = []

    class N:
        def send(self, subject, body):
            sent.append(subject)
    d = Dispatcher(Router({"water": StubAgent("water")}), wait_s=0, notifier=N())
    d.feed(at(0), [alert(at(0), severity="critical")])
    assert len(sent) == 1
    d2 = Dispatcher(Router({"water": StubAgent("water")}), wait_s=0, notifier=N())
    d2.feed(at(0), [alert(at(0), severity="low")]); d2.tick(at(60)); d2.flush(at(60))
    assert len(sent) == 1


def test_a_broken_notifier_never_breaks_reporting():
    from agents.dispatcher import Dispatcher

    class Broken:
        def send(self, *a):
            raise RuntimeError("smtp down")
    d = Dispatcher(Router({"water": StubAgent("water")}), notifier=Broken())
    (out,) = d.feed(at(0), [alert(at(0), severity="critical")])
    assert out.report.problem == "p"


def test_report_message_is_readable():
    subject, body = report_message(_report(), "critical")
    assert "WATER" in subject and "Pump 2" in subject and "replace seal" in body


# ---------- backup ----------

def test_backup_makes_a_readable_copy_and_keeps_only_the_newest(tmp_path):
    db = tmp_path / "reports.db"
    con = sqlite3.connect(db); con.execute("CREATE TABLE t(x)"); con.execute("INSERT INTO t VALUES (42)"); con.commit(); con.close()
    t = datetime(2026, 1, 1)
    copies = [backup_db(db, tmp_path / "b", keep=2, now=t + timedelta(minutes=i)) for i in range(4)]
    assert sqlite3.connect(copies[-1]).execute("SELECT x FROM t").fetchone() == (42,)
    assert sorted(p.name for p in (tmp_path / "b").iterdir()) == sorted(c.name for c in copies[-2:])
    assert backup_db(tmp_path / "missing.db", tmp_path / "b") is None


# ---------- health ----------

def test_health_goes_stalled_when_data_stops_and_recovers():
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    h = Health(stale_after_s=60)
    h.started = t0
    h.beat(5, now=t0 + timedelta(seconds=10))
    assert h.snapshot(t0 + timedelta(seconds=30))["status"] == "ok"
    assert h.snapshot(t0 + timedelta(seconds=100))["status"] == "stalled"
    h.beat(1, now=t0 + timedelta(seconds=101))
    assert h.snapshot(t0 + timedelta(seconds=110))["status"] == "ok"
    h.error(ValueError("bad row"))
    assert h.snapshot(t0 + timedelta(seconds=110))["status"] == "degraded"


def test_health_file_is_written_whole(tmp_path):
    h = Health(); h.beat(3); h.write(tmp_path / "x" / "health.json")
    assert json.loads((tmp_path / "x" / "health.json").read_text())["readings"] == 3


# ---------- users, roles, audit, /health ----------

def test_user_tokens_are_hashed_and_checked(tmp_path):
    users = UserStore(tmp_path / "u.json")
    token = users.add("alice", "approver")
    assert token not in (tmp_path / "u.json").read_text()
    assert users.check(token).name == "alice" and users.check(token).can_approve
    assert users.check("wrong") is None and users.check("") is None
    assert UserStore(tmp_path / "u.json").check(token).name == "alice"           # survives a restart
    with pytest.raises(ValueError):
        users.add("alice")
    with pytest.raises(ValueError):
        users.add("bob", "boss")


def _call(url, data=None):
    try:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None)
        return urllib.request.urlopen(req).status, None
    except urllib.error.HTTPError as e:
        return e.code, None


def test_page_roles_decisions_and_audit(tmp_path):
    store, users = ReportStore(), UserStore(tmp_path / "u.json")
    viewer, approver = users.add("vera", "viewer"), users.add("alan", "approver")
    rid = store.save(_report())
    health = tmp_path / "h.json"
    server = make_server(store, 0, users=users, health_file=health)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        assert _call(base + "/reports")[0] == 403                                     # no token
        assert _call(base + f"/reports?token={viewer}")[0] == 200
        assert _call(base + "/decide", {"id": rid, "decision": "approved", "token": viewer, "by": "vera"})[0] == 403
        assert store.get(rid)["status"] == "pending"
        assert _call(base + "/decide", {"id": rid, "decision": "approved", "token": "nope"})[0] == 403
        assert _call(base + "/decide", {"id": rid, "decision": "approved", "token": approver, "by": "someone else"})[0] == 200
        done = store.get(rid)
        assert done["status"] == "approved" and done["decided_by"] == "alan"          # the user, not the typed name
        actions = [a["action"] for a in store.audit()]
        assert "approved" in actions and any(a.startswith("refused") for a in actions)
        assert json.loads(urllib.request.urlopen(base + "/health").read())["status"] == "unknown"
        h = Health(); h.beat(1); h.write(health)
        assert json.loads(urllib.request.urlopen(base + "/health").read())["status"] == "ok"
    finally:
        server.shutdown()


# ---------- dashboard ----------

def _decided_store():
    store = ReportStore()
    rid = store.save(_report("INC-1", "Pump seal leak", "Pump 2"))
    return store, rid


def test_dashboard_is_green_when_nothing_is_open_and_red_when_something_is():
    from agents.dashboard import render_dashboard
    store = ReportStore()
    green = render_dashboard(store.list(), store.runs())
    assert "EVERYTHING IS GOOD" in green and "banner green" in green and "OPEN ALERT" not in green
    store, rid = _decided_store()
    red = render_dashboard(store.list(), store.runs())
    assert "1 OPEN ALERT" in red and "banner red" in red and "Pump seal leak" in red
    store.decide(rid, "approved", "alice")                      # an engineer handled it: green again
    assert "EVERYTHING IS GOOD" in render_dashboard(store.list(), store.runs())


def test_dashboard_tiles_show_which_system_is_red():
    from agents.dashboard import render_dashboard
    store, _ = _decided_store()
    page = render_dashboard(store.list(), store.runs())
    assert page.count('class="tile red"') == 1 and page.count('class="tile green"') >= 8


def test_dashboard_says_when_the_data_stopped():
    from agents.dashboard import render_dashboard
    assert "NO NEW DATA" in render_dashboard([], [], {"status": "stalled"})


def test_runs_are_recorded_and_shown():
    from agents.data_source import ListDataSource
    from agents.dashboard import render_dashboard
    from agents.dispatcher import Dispatcher
    from agents.pipeline import run_recorded
    from agents.router import build_router
    from detector.detector import Detector
    from simulator.scenarios import run_normal, run_scenario
    from tests.fakes import diagnose_generic
    store = ReportStore()
    for name, run in (("normal", run_normal(duration_s=3600)), ("WTR-01", run_scenario("WTR-01"))):
        d = Dispatcher(build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings)), store=store)
        run_recorded(store, name, run.readings, Detector(), d)
    ok, bad = reversed(store.runs())
    assert (ok["alerts"], ok["reports"]) == (0, 0) and bad["alerts"] > 0 and bad["reports"] >= 1
    page = render_dashboard(store.list(), store.runs())
    assert "rok" in page and "ralert" in page and "WTR-01" in page


def test_dashboard_and_nav_links_are_served(tmp_path):
    store, _ = _decided_store()
    server = make_server(store, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        assert "1 OPEN ALERT" in urllib.request.urlopen(base + "/").read().decode()
        assert "/reports" in urllib.request.urlopen(base + "/").read().decode()
    finally:
        server.shutdown()


# ---------- the website: navigation and approving ----------

def _site(store, tmp_path, **kw):
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "docs" / "llm_eval_x.html").write_text("<h1>eval page</h1>")
    server = make_server(store, 0, docs=tmp_path / "docs", **kw)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _get(url):
    try:
        r = urllib.request.urlopen(url)
        return r.status, r.read().decode()
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode()


def _post(url, data):
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, data=urllib.parse.urlencode(data).encode()))
        return r.status, r.read().decode(), r.url
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode(), url


def test_clicking_a_red_tile_and_an_alert_card_goes_to_the_right_page(tmp_path):
    store, rid = _decided_store()
    server, base = _site(store, tmp_path)
    try:
        status, home = _get(base + "/")
        assert status == 200 and f"/report?id={rid}" in home and "/reports?system=water&amp;status=pending" in home
        status, listing = _get(base + "/reports?system=water&status=pending")
        assert status == 200 and "Pump seal leak" in listing
        assert "Pump seal leak" not in _get(base + "/reports?system=electricity")[1]
        status, detail = _get(base + f"/report?id={rid}")
        assert status == 200 and "Approve</button>" in detail and "replace seal" in detail
        assert _get(base + "/report?id=999")[0] == 404 and _get(base + "/nope")[0] == 404
    finally:
        server.shutdown()


def test_approving_works_and_a_missing_name_gives_a_readable_message(tmp_path):
    store, rid = _decided_store()
    server, base = _site(store, tmp_path)
    try:
        status, body, _ = _post(base + "/decide", {"id": rid, "decision": "approved", "by": "", "token": ""})
        assert status == 400 and "type your name" in body and store.get(rid)["status"] == "pending"
        status, body, url = _post(base + "/decide", {"id": rid, "decision": "approved", "by": "Asha", "token": ""})
        assert status == 200 and "marked approved" in body and store.get(rid)["decided_by"] == "Asha"
        status, body, _ = _post(base + "/decide", {"id": rid, "decision": "rejected", "by": "Ben", "token": ""})
        assert status == 400 and "already approved" in body
        assert "EVERYTHING IS GOOD" in _get(base + "/")[1]                 # the alert is handled: green again
    finally:
        server.shutdown()


def test_the_files_page_lists_ai_checks_and_cannot_read_other_files(tmp_path):
    server, base = _site(ReportStore(), tmp_path)
    try:
        assert "llm_eval_x.html" in _get(base + "/files")[1]
        assert _get(base + "/files/llm_eval_x.html")[1] == "<h1>eval page</h1>"
        assert _get(base + "/files/..%2F..%2Fetc%2Fpasswd")[0] == 404
        assert _get(base + "/files/secret.txt")[0] == 404
    finally:
        server.shutdown()


def test_the_shared_token_is_kept_in_every_link(tmp_path):
    store, rid = _decided_store()
    server, base = _site(store, tmp_path, token="s3cret")
    try:
        assert _get(base + "/")[0] == 403
        home = _get(base + "/?token=s3cret")[1]
        assert "token=s3cret" in home and f"/report?id={rid}&amp;token=s3cret" in home
    finally:
        server.shutdown()
