"""Functional tests of the website, one real HTTP request at a time, the way a person uses it.
Each test's first docstring line is the plain-English case; `scripts/functional_report.py` turns the results
into docs/functional_report.html. Group = the part before ' :: '."""
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import replace

import pytest

from agents.health import Health
from agents.report import Report
from agents.report_store import ReportStore
from agents.users import UserStore
from scripts.serve_reports import make_server


def rep(incident="INC-1", system="water", problem="Pump seal leak", location="Pump 2", **kw):
    return Report(incident, system, problem, location, "worn seal", ("replace seal", "check shaft"), "evidence text", ("rb1",), **kw)


@pytest.fixture
def site(tmp_path):
    made = []

    def build(store=None, **kw):
        (tmp_path / "docs").mkdir(exist_ok=True)
        (tmp_path / "docs" / "check.html").write_text("<h1>check page</h1>")
        (tmp_path / "docs" / "notes.txt").write_text("secret")
        server = make_server(store or ReportStore(), 0, docs=tmp_path / "docs", **kw)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        made.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"
    yield build
    for s in made:
        s.shutdown()


def get(url):
    try:
        r = urllib.request.urlopen(url)
        return r.status, r.read().decode()
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode()


def post(url, **data):
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, data=urllib.parse.urlencode(data).encode()))
        return r.status, r.read().decode()
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode()


# ===================== Dashboard =====================

def test_dashboard_empty_system_is_green(site):
    """Dashboard :: Nothing has happened yet: green banner, every tile green"""
    s, html = get(site() + "/")
    assert s == 200 and "EVERYTHING IS GOOD" in html and 'class="tile red"' not in html and 'class="tile green"' in html


def test_dashboard_open_alert_turns_banner_and_tile_red(site):
    """Dashboard :: One open alert: red banner and only that system's tile red"""
    st = ReportStore(); st.save(rep())
    html = get(site(st) + "/")[1]
    assert "1 OPEN ALERT<" in html and "banner red" in html and html.count('class="tile red"') == 1


def test_dashboard_counts_each_incident_once_even_with_updates(site):
    """Dashboard :: An incident with three versions counts as ONE alert"""
    st = ReportStore()
    for reason in ("initial", "update", "critical"):
        st.save(rep(), reason)
    html = get(site(st) + "/")[1]
    assert "1 OPEN ALERT<" in html and html.count('class="alert"') == 1


def test_dashboard_two_systems_two_red_tiles(site):
    """Dashboard :: Alerts in two systems: two red tiles, banner says 2"""
    st = ReportStore(); st.save(rep()); st.save(rep("INC-2", "electricity", "Power outage", "Feeder 1"))
    html = get(site(st) + "/")[1]
    assert "2 OPEN ALERTS" in html and html.count('class="tile red"') == 2


def test_dashboard_tile_links_to_that_systems_open_reports(site):
    """Dashboard :: Clicking a red tile opens that system's open reports"""
    st = ReportStore(); st.save(rep()); st.save(rep("INC-2", "electricity", "Power outage", "Feeder 1"))
    base = site(st)
    assert "/reports?system=water&amp;status=pending" in get(base + "/")[1]
    s, html = get(base + "/reports?system=water&status=pending")
    assert s == 200 and "Pump seal leak" in html and "Power outage" not in html


def test_dashboard_green_tile_links_to_system_reports(site):
    """Dashboard :: Clicking a green tile opens that system's reports (even if none)"""
    base = site()
    assert 'href="/reports?system=safety"' in get(base + "/")[1]
    assert get(base + "/reports?system=safety")[0] == 200


def test_dashboard_alert_card_opens_the_report(site):
    """Dashboard :: Clicking an alert card opens that report with Approve and Reject"""
    st = ReportStore(); rid = st.save(rep())
    base = site(st)
    assert f"/report?id={rid}" in get(base + "/")[1]
    s, html = get(base + f"/report?id={rid}")
    assert s == 200 and "Approve</button>" in html and "Reject</button>" in html


def test_dashboard_amber_when_data_stopped(site, tmp_path):
    """Dashboard :: Monitor reports 'stalled': amber 'no new data' banner"""
    h = Health(stale_after_s=-1); h.write(tmp_path / "h.json")
    assert "NO NEW DATA" in get(site(health_file=tmp_path / "h.json") + "/")[1]


def test_dashboard_failed_run_is_amber(site):
    """Dashboard :: A run that crashed is shown as FAILED, not hidden"""
    st = ReportStore(); rid = st.start_run("feed.csv", "feed"); st.finish_run(rid, 10, 0, 0, "failed: ValueError: bad")
    html = get(site(st) + "/")[1]
    assert "FAILED" in html and "rfail" in html


def test_dashboard_runs_green_and_red(site):
    """Dashboard :: Runs list: a quiet run is green OK, a run with alerts is red ALERT"""
    st = ReportStore()
    a = st.start_run("normal day", "scenario"); st.finish_run(a, 1000, 0, 0)
    b = st.start_run("WTR-01", "scenario"); st.finish_run(b, 1000, 2, 1)
    html = get(site(st) + "/")[1]
    assert "rok" in html and "ralert" in html and ">OK<" in html and ">ALERT<" in html


def test_dashboard_refreshes_itself(site):
    """Dashboard :: The page reloads itself every few seconds"""
    assert 'http-equiv="refresh"' in get(site() + "/")[1]


def test_dashboard_alias_path(site):
    """Dashboard :: /dashboard works as well as /"""
    assert get(site() + "/dashboard")[0] == 200


# ===================== Reports list =====================

def test_reports_list_shows_everything(site):
    """Reports list :: All reports are listed with counts"""
    st = ReportStore(); st.save(rep()); st.save(rep("INC-2", "electricity", "Power outage", "Feeder 1"))
    html = get(site(st) + "/reports")[1]
    assert "Pump seal leak" in html and "Power outage" in html and "2 waiting for a decision, 2 in total" in html


def test_reports_filter_by_status(site):
    """Reports list :: Filter by status shows only that status"""
    st = ReportStore(); a = st.save(rep()); st.save(rep("INC-2", problem="Other fault")); st.decide(a, "approved", "Asha")
    base = site(st)
    assert "Other fault" in get(base + "/reports?status=pending")[1] and "Pump seal leak" not in get(base + "/reports?status=pending")[1]
    assert "Pump seal leak" in get(base + "/reports?status=approved")[1]


def test_reports_filter_by_system_and_status_together(site):
    """Reports list :: System and status filters combine"""
    st = ReportStore(); st.save(rep()); st.save(rep("INC-2", "electricity", "Power outage", "Feeder 1"))
    html = get(site(st) + "/reports?system=electricity&status=pending")[1]
    assert "Power outage" in html and "Pump seal leak" not in html


def test_reports_unknown_filter_shows_nothing_not_an_error(site):
    """Reports list :: A made-up filter gives an empty list, not a crash"""
    s, html = get(site() + "/reports?system=nonsense&status=whatever")
    assert s == 200 and "No reports match" in html


def test_reports_html_in_data_is_escaped(site):
    """Reports list :: HTML or script inside a report is shown as text, never run"""
    st = ReportStore(); st.save(rep(problem="<script>alert(1)</script>", location="<b>x</b>"))
    html = get(site(st) + "/reports")[1]
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html and "<b>x</b>" not in html


# ===================== One report =====================

def test_report_detail_shows_all_parts(site):
    """Report page :: Shows problem, place, cause, steps, evidence, runbooks"""
    st = ReportStore(); rid = st.save(rep(warnings=("check the place",)))
    html = get(site(st) + f"/report?id={rid}")[1]
    for part in ("Pump seal leak", "Pump 2", "worn seal", "replace seal", "check shaft", "evidence text", "rb1", "check the place"):
        assert part in html


def test_report_unknown_id_is_404_page(site):
    """Report page :: A report number that does not exist gives a clear 404"""
    s, html = get(site() + "/report?id=999")
    assert s == 404 and "Report not found" in html


def test_report_bad_id_is_404_page(site):
    """Report page :: A non-numeric or missing id gives a clear 404, not a crash"""
    base = site()
    assert get(base + "/report?id=abc")[0] == 404 and get(base + "/report")[0] == 404 and get(base + "/report?id=-1")[0] == 404


def test_report_old_version_points_to_the_newer_one(site):
    """Report page :: An older version tells you a newer one exists and lists all versions"""
    st = ReportStore(); a = st.save(rep(), "initial"); b = st.save(rep(), "update")
    html = get(site(st) + f"/report?id={a}")[1]
    assert f"open report {b}" in html and "All versions of this incident" in html


# ===================== Approve / Reject =====================

def test_approve_with_a_name_works_and_confirms(site):
    """Approve :: Name typed, Approve clicked: saved, page says so"""
    st = ReportStore(); rid = st.save(rep()); base = site(st)
    s, html = post(base + "/decide", id=rid, decision="approved", by="Asha", note="ok", token="")
    assert s == 200 and "marked approved" in html and st.get(rid)["status"] == "approved"
    assert (st.get(rid)["decided_by"], st.get(rid)["note"]) == ("Asha", "ok")


def test_reject_works(site):
    """Approve :: Reject is saved as rejected"""
    st = ReportStore(); rid = st.save(rep())
    assert post(site(st) + "/decide", id=rid, decision="rejected", by="Ben", token="")[0] == 200
    assert st.get(rid)["status"] == "rejected"


@pytest.mark.parametrize("name", ["", "   "])
def test_approve_without_a_name_gives_a_readable_message(site, name):
    """Approve :: Empty or blank name: friendly message, nothing saved"""
    st = ReportStore(); rid = st.save(rep())
    s, html = post(site(st) + "/decide", id=rid, decision="approved", by=name, token="")
    assert s == 400 and "type your name" in html and st.get(rid)["status"] == "pending"


def test_deciding_twice_is_refused_clearly(site):
    """Approve :: A second decision on the same report is refused with a clear message"""
    st = ReportStore(); rid = st.save(rep()); base = site(st)
    post(base + "/decide", id=rid, decision="approved", by="Asha", token="")
    s, html = post(base + "/decide", id=rid, decision="rejected", by="Ben", token="")
    assert s == 400 and "already approved" in html and st.get(rid)["status"] == "approved"


def test_deciding_on_a_report_that_does_not_exist(site):
    """Approve :: A report number that does not exist gives a clear message"""
    s, html = post(site() + "/decide", id=999, decision="approved", by="Asha", token="")
    assert s == 400 and "Could not save" in html


@pytest.mark.parametrize("fields", [dict(decision="approved", by="A"), dict(id="x", decision="approved", by="A"),
                                    dict(id="1", decision="maybe", by="A"), dict(id="1", by="A")])
def test_approve_with_bad_form_data_never_crashes(site, fields):
    """Approve :: Missing id, non-numeric id, invalid or missing decision: clear error, no crash"""
    st = ReportStore(); st.save(rep())
    s, html = post(site(st) + "/decide", token="", **fields)
    assert s == 400 and "Could not save the decision" in html and st.list("pending")


def test_name_and_note_with_html_are_stored_safely(site):
    """Approve :: Name or note containing HTML is shown as text"""
    st = ReportStore(); rid = st.save(rep()); base = site(st)
    post(base + "/decide", id=rid, decision="approved", by="<i>Eve</i>", note="<script>x()</script>", token="")
    html = get(base + f"/report?id={rid}")[1]
    assert "<script>x()</script>" not in html and "&lt;script&gt;" in html and "<i>Eve</i>" not in html


def test_approving_the_last_alert_turns_the_dashboard_green(site):
    """Approve :: After the only alert is approved, the dashboard is green again"""
    st = ReportStore(); rid = st.save(rep()); base = site(st)
    assert "banner red" in get(base + "/")[1]
    post(base + "/decide", id=rid, decision="approved", by="Asha", token="")
    html = get(base + "/")[1]
    assert "EVERYTHING IS GOOD" in html and "banner red" not in html


def test_approving_the_newest_version_covers_the_older_ones(site):
    """Approve :: One approval closes every older version of the same incident (the 'still asking' bug)"""
    st = ReportStore(); ids = [st.save(rep(), r) for r in ("initial", "update", "critical")]; base = site(st)
    post(base + "/decide", id=ids[-1], decision="approved", by="Asha", token="")
    assert [st.get(i)["status"] for i in ids] == ["superseded", "superseded", "approved"]
    assert "EVERYTHING IS GOOD" in get(base + "/")[1] and st.list("pending") == []


def test_approving_an_old_version_leaves_the_newer_update_open(site):
    """Approve :: A newer update that arrived after your decision is asked about again (new information)"""
    st = ReportStore(); a = st.save(rep(), "initial"); b = st.save(rep(), "update"); base = site(st)
    post(base + "/decide", id=a, decision="approved", by="Asha", token="")
    assert st.get(b)["status"] == "pending" and "1 OPEN ALERT<" in get(base + "/")[1]


def test_an_update_after_approval_reopens_the_alert(site):
    """Approve :: After approving, a brand-new update to the same incident turns the dashboard red again"""
    st = ReportStore(); a = st.save(rep(), "initial"); base = site(st)
    post(base + "/decide", id=a, decision="approved", by="Asha", token="")
    assert "banner green" in get(base + "/")[1]
    st.save(rep(), "update")
    assert "banner red" in get(base + "/")[1]


def test_two_people_approving_at_once_only_one_wins(site):
    """Approve :: Two simultaneous decisions on one report: exactly one is saved"""
    st = ReportStore(); rid = st.save(rep()); base = site(st); out = []
    def go(name, decision):
        out.append(post(base + "/decide", id=rid, decision=decision, by=name, token="")[0])
    t = [threading.Thread(target=go, args=(n, d)) for n, d in (("A", "approved"), ("B", "rejected"))]
    [x.start() for x in t]; [x.join() for x in t]
    assert sorted(out) == [200, 400] and st.get(rid)["status"] in ("approved", "rejected")


def test_the_approve_form_asks_for_a_name_only_when_not_signed_in(site, tmp_path):
    """Approve :: Form shows a name box for anonymous users, none for signed-in people"""
    st = ReportStore(); rid = st.save(rep())
    assert 'name="by"' in get(site(st) + f"/report?id={rid}")[1]
    users = UserStore(tmp_path / "u.json"); tok = users.add("alan", "approver")
    html = get(site(st, users=users) + f"/report?id={rid}&token={tok}")[1]
    assert 'name="by"' not in html and "Signed in as <b>alan</b>" in html


# ===================== Logins and roles =====================

def test_login_required_when_users_exist(site, tmp_path):
    """Login :: No token or wrong token: sign-in page, 403"""
    users = UserStore(tmp_path / "u.json"); users.add("alan", "approver")
    base = site(users=users)
    assert get(base + "/")[0] == 403 and get(base + "/?token=wrong")[0] == 403 and "Access token needed" in get(base + "/")[1]


def test_viewer_can_look_but_not_decide(site, tmp_path):
    """Login :: A viewer sees reports, has no buttons, and cannot approve by sending the form anyway"""
    st = ReportStore(); rid = st.save(rep())
    users = UserStore(tmp_path / "u.json"); tok = users.add("vera", "viewer")
    base = site(st, users=users)
    html = get(base + f"/report?id={rid}&token={tok}")[1]
    assert "Approve</button>" not in html and "may view" in html or "not approve" in html
    s, page = post(base + "/decide", id=rid, decision="approved", token=tok)
    assert s == 403 and st.get(rid)["status"] == "pending"


def test_approver_decision_uses_their_own_name(site, tmp_path):
    """Login :: A signed-in approver cannot decide under someone else's name"""
    st = ReportStore(); rid = st.save(rep())
    users = UserStore(tmp_path / "u.json"); tok = users.add("alan", "approver")
    post(site(st, users=users) + "/decide", id=rid, decision="approved", by="Someone Else", token=tok)
    assert st.get(rid)["decided_by"] == "alan"


def test_every_decision_and_refusal_is_audited(site, tmp_path):
    """Login :: Decisions and refused attempts are written to the audit log"""
    st = ReportStore(); rid = st.save(rep())
    users = UserStore(tmp_path / "u.json"); tok = users.add("alan", "approver"); base = site(st, users=users)
    post(base + "/decide", id=rid, decision="approved", token="wrong")
    post(base + "/decide", id=rid, decision="approved", token=tok)
    actions = [a["action"] for a in st.audit()]
    assert "approved" in actions and any(a.startswith("refused") for a in actions)


def test_token_survives_every_link(site):
    """Login :: With a shared token, every link on every page keeps the token"""
    st = ReportStore(); rid = st.save(rep()); base = site(st, token="s3cret")
    home = get(base + "/?token=s3cret")[1]
    assert f"/report?id={rid}&amp;token=s3cret" in home and "/reports?system=water&amp;status=pending&amp;token=s3cret" in home
    _, detail = get(base + f"/report?id={rid}&token=s3cret")
    assert 'name="token" value="s3cret"' in detail
    s, _ = post(base + "/decide", id=rid, decision="approved", by="Asha", token="s3cret")
    assert s == 200 and st.get(rid)["status"] == "approved"


# ===================== Files, health, errors =====================

def test_files_page_lists_and_serves_html(site):
    """Files :: AI-check pages are listed and open inside the site"""
    base = site()
    assert "check.html" in get(base + "/files")[1] and get(base + "/files/check.html")[1] == "<h1>check page</h1>"


def test_files_cannot_read_other_files(site):
    """Files :: Path tricks and non-HTML files are refused"""
    base = site()
    for path in ("/files/notes.txt", "/files/..%2F..%2Fetc%2Fpasswd", "/files/%2e%2e/x.html", "/files/missing.html"):
        assert get(base + path)[0] == 404


def test_health_endpoint_states(site, tmp_path):
    """Health :: /health says unknown, ok, or stalled (503), with no login needed"""
    path = tmp_path / "h.json"
    base = site(health_file=path)
    assert json.loads(get(base + "/health")[1])["status"] == "unknown"
    h = Health(); h.beat(5); h.write(path)
    assert json.loads(get(base + "/health")[1])["status"] == "ok"
    h2 = Health(stale_after_s=-1); h2.write(path)
    assert get(base + "/health")[0] == 503


def test_unknown_pages_are_clear_404s(site):
    """Errors :: Unknown address or POST target gives a readable 404 page"""
    base = site()
    s, html = get(base + "/nope")
    assert s == 404 and "Page not found" in html and post(base + "/nope", a="b")[0] == 404


def test_menu_is_on_every_page(site):
    """Navigation :: Dashboard, Reports and AI checks menu appears on every page"""
    st = ReportStore(); rid = st.save(rep()); base = site(st)
    for path in ("/", "/reports", f"/report?id={rid}", "/files", "/nope"):
        html = get(base + path)[1]
        assert ">Dashboard<" in html and ">Reports<" in html and ">AI checks<" in html, path


# ===================== Whole chain feeding the website =====================

def test_chain_normal_day_is_green_and_fault_is_red(site):
    """Whole chain :: A normal simulated day gives a green run; a fault gives a red run and an open alert"""
    from agents.data_source import ListDataSource
    from agents.dispatcher import Dispatcher
    from agents.llm import FakeLLM
    from agents.pipeline import run_recorded
    from agents.router import build_router
    from detector.detector import Detector
    from simulator.scenarios import run_normal, run_scenario
    from tests.fakes import diagnose_generic
    st = ReportStore(); base = site(st)
    for name, run in (("normal day", run_normal(duration_s=3600)),):
        d = Dispatcher(build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings)), store=st)
        run_recorded(st, name, run.readings, Detector(), d)
    assert "EVERYTHING IS GOOD" in get(base + "/")[1]
    run = run_scenario("WTR-01")
    d = Dispatcher(build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings)), store=st)
    run_recorded(st, "WTR-01", run.readings, Detector(), d)
    html = get(base + "/")[1]
    assert "OPEN ALERT" in html and "Line 3" in html and "banner red" in html
    rid = st.list("pending")[0]["id"]
    post(base + "/decide", id=rid, decision="approved", by="Asha", token="")
    assert "EVERYTHING IS GOOD" in get(base + "/")[1]


@pytest.mark.parametrize("scenario", ["WTR-01", "TMP-01", "PWR-01", "MCH-01", "XSY-01", "AIR-04", "FIR-01", "EFF-03"])
def test_chain_every_sample_scenario_ends_green_after_one_approval_per_incident(site, scenario):
    """Whole chain :: Each sample fault: red alert on the dashboard, green after one approval per incident"""
    from simulator.scenarios import SCENARIOS
    if scenario not in SCENARIOS:
        pytest.skip("scenario not in the catalogue")
    from agents.data_source import ListDataSource
    from agents.dispatcher import Dispatcher
    from agents.llm import FakeLLM
    from agents.pipeline import run_recorded
    from agents.router import build_router
    from detector.detector import Detector
    from simulator.scenarios import run_scenario
    from tests.fakes import diagnose_generic
    st = ReportStore(); base = site(st)
    run = run_scenario(scenario)
    d = Dispatcher(build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings)), store=st)
    run_recorded(st, scenario, run.readings, Detector(), d)
    assert "banner red" in get(base + "/")[1]
    for row in st.latest():                                    # one click per incident, as a person would
        if row["status"] == "pending":
            assert post(base + "/decide", id=row["id"], decision="approved", by="Asha", token="")[0] == 200
    assert "EVERYTHING IS GOOD" in get(base + "/")[1]


# ===================== What happens when you approve =====================

def test_approve_shows_who_when_and_note_on_the_report(site):
    """After approval :: The report page shows the decision, the approver, the note, and no more form"""
    st = ReportStore(); rid = st.save(rep()); base = site(st)
    post(base + "/decide", id=rid, decision="approved", by="Asha", note="valve replaced", token="")
    html = get(base + f"/report?id={rid}")[1]
    assert "Asha" in html and "valve replaced" in html and "Approve</button>" not in html and 'class="card decide-card approved"' in html


def test_report_steps_move_from_waiting_to_closed(site):
    """After approval :: The progress steps show 'waiting for you' before and 'decided' after"""
    st = ReportStore(); rid = st.save(rep()); base = site(st)
    assert "waiting for you" in get(base + f"/report?id={rid}")[1]
    post(base + "/decide", id=rid, decision="rejected", by="Ben", token="")
    html = get(base + f"/report?id={rid}")[1]
    assert "waiting for you" not in html and "decided" in html and "Rejected" in html


def test_the_report_page_explains_what_approving_does(site):
    """After approval :: Before deciding, the page says what approve and reject do and that no equipment is controlled"""
    st = ReportStore(); rid = st.save(rep())
    html = get(site(st) + f"/report?id={rid}")[1]
    assert "What happens when you decide" in html and "Neither controls any equipment" in html


def test_decision_is_written_to_the_audit_trail_and_activity_page(site):
    """After approval :: The decision appears in the report's audit trail and on the Activity page"""
    st = ReportStore(); rid = st.save(rep()); base = site(st)
    post(base + "/decide", id=rid, decision="approved", by="Asha", note="done", token="")
    assert "Audit trail" in get(base + f"/report?id={rid}")[1]
    status, activity = get(base + "/activity")
    assert status == 200 and "Asha" in activity and "approved" in activity and f"report {rid}" in activity


def test_activity_page_records_refused_attempts(site, tmp_path):
    """After approval :: A refused attempt (bad token) is visible on the Activity page"""
    st = ReportStore(); rid = st.save(rep())
    users = UserStore(tmp_path / "u.json"); users.add("alan", "approver"); tok = users.add("vera", "viewer")
    base = site(st, users=users)
    post(base + "/decide", id=rid, decision="approved", token=tok)
    assert "refused" in get(base + f"/activity?token={tok}")[1]


def test_team_is_notified_when_someone_decides(site):
    """After approval :: A message is sent to the notification channel; a broken channel does not undo the decision"""
    sent = []

    class N:
        def send(self, subject, body):
            sent.append(subject)

    class Broken:
        def send(self, *a):
            raise RuntimeError("smtp down")
    st = ReportStore(); a = st.save(rep()); b = st.save(rep("INC-2", problem="Other"))
    post(site(st, notifier=N()) + "/decide", id=a, decision="approved", by="Asha", token="")
    assert sent == [f"Report {a} approved by Asha"]
    assert post(site(st, notifier=Broken()) + "/decide", id=b, decision="rejected", by="Ben", token="")[0] == 200
    assert st.get(b)["status"] == "rejected"


def test_dashboard_feed_lists_decisions_and_one_line_per_incident(site):
    """After approval :: The dashboard's activity feed shows who decided, with one 'new report' line per incident"""
    st = ReportStore(); st.save(rep(), "initial"); b = st.save(rep(), "update"); base = site(st)
    post(base + "/decide", id=b, decision="approved", by="Asha", token="")
    html = get(base + "/")[1]
    assert 'Asha approved &quot;Pump seal leak&quot;' in html and html.count("New water report: Pump seal leak") == 1


def test_status_pill_on_every_page_follows_the_alerts(site):
    """Navigation :: The pill at the top says 'N open alerts' (red) or 'All systems normal' (green) on every page"""
    st = ReportStore(); rid = st.save(rep()); base = site(st)
    for path in ("/", "/reports", f"/report?id={rid}"):
        assert "1 open alert" in get(base + path)[1]
    post(base + "/decide", id=rid, decision="approved", by="Asha", token="")
    for path in ("/", "/reports", "/activity"):
        assert "All systems normal" in get(base + path)[1]


def test_reports_table_rows_are_links_and_searchable(site):
    """Reports list :: Each row links to its report and the page has a search box"""
    st = ReportStore(); rid = st.save(rep())
    html = get(site(st) + "/reports")[1]
    assert f'data-href="/report?id={rid}"' in html and 'id="q"' in html
