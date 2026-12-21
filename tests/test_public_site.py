"""The PUBLIC website: sign-in, session cookie, CSRF, rate limit, headers. Real HTTP requests, no redirects followed."""
import http.client
import re
import threading
import urllib.parse

import pytest

from agents.auth import LoginLimiter, Sessions
from agents.report import Report
from agents.report_store import ReportStore
from agents.users import UserStore
from scripts.serve_reports import make_server

APPROVER_KEY, VIEWER_KEY = "approver-key-0123456789", "viewer-key-0123456789"


def rep():
    return Report("INC-1", "water", "Pump seal leak", "Pump 2", "worn seal", ("replace seal",), "evidence", ("rb1",))


@pytest.fixture
def public(tmp_path):
    made = []

    def build(**kw):
        users = UserStore(tmp_path / "users.json")
        users.bootstrap_from_env(f"asha:approver:{APPROVER_KEY},vera:viewer:{VIEWER_KEY}")
        store = ReportStore()
        store.save(rep())
        server = make_server(store, 0, users=users, public=True, secure_cookie=kw.pop("secure_cookie", True), **kw)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        made.append(server)
        return server.server_address[1], store
    yield build
    for s in made:
        s.shutdown()


class Browser:
    """A tiny browser that keeps cookies and never follows redirects, so every step is visible."""
    def __init__(self, port):
        self.port, self.cookie = port, ""

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        h = dict(headers or {})
        if self.cookie:
            h["Cookie"] = self.cookie
        if body is not None:
            body = urllib.parse.urlencode(body)
            h["Content-Type"] = "application/x-www-form-urlencoded"
        conn.request(method, path, body, h)
        r = conn.getresponse()
        text = r.read().decode()
        for k, v in r.getheaders():
            if k.lower() == "set-cookie":
                self.cookie = v.split(";")[0] if "Max-Age=0" not in v else ""
                self.last_set_cookie = v
        return r.status, text, dict(r.getheaders())

    def login(self, key):
        return self.req("POST", "/login", {"key": key})


def csrf_of(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def test_visiting_without_signing_in_goes_to_the_login_page(public):
    port, _ = public()
    status, _, headers = Browser(port).req("GET", "/reports")
    assert status == 303 and headers["Location"] == "/login"


def test_login_page_is_shown_and_health_stays_open(public):
    port, _ = public()
    b = Browser(port)
    s, html, _ = b.req("GET", "/login")
    assert s == 200 and 'type="password"' in html
    assert b.req("GET", "/health")[0] == 200


def test_a_wrong_key_is_refused_and_logged_and_no_cookie_is_given(public):
    port, store = public()
    b = Browser(port)
    s, html, headers = b.login("totally-wrong-key-000000")
    assert s == 403 and "not valid" in html and "Set-Cookie" not in headers
    assert any(a["action"] == "refused: wrong key" for a in store.audit(10))


def test_a_right_key_gives_a_safe_cookie_and_no_key_in_any_url(public):
    port, _ = public()
    b = Browser(port)
    s, _, headers = b.login(APPROVER_KEY)
    assert s == 303 and headers["Location"] == "/"
    cookie = b.last_set_cookie
    assert all(flag in cookie for flag in ("HttpOnly", "SameSite=Strict", "Secure", "Path=/"))
    s, html, _ = b.req("GET", "/")
    assert s == 200 and "Signed in as <b>asha</b>" in html
    assert "token=" not in html and APPROVER_KEY not in html          # nothing secret in links


def test_every_page_has_the_security_headers(public):
    port, _ = public()
    b = Browser(port)
    b.login(APPROVER_KEY)
    for path in ("/", "/reports", "/login"):
        _, _, h = b.req("GET", path)
        assert h["X-Frame-Options"] == "DENY" and h["X-Content-Type-Options"] == "nosniff"
        assert "frame-ancestors 'none'" in h["Content-Security-Policy"] and h["Cache-Control"] == "no-store"
        assert "Strict-Transport-Security" in h


def test_approve_works_with_the_csrf_value_and_is_recorded_under_the_users_name(public):
    port, store = public()
    b = Browser(port)
    b.login(APPROVER_KEY)
    _, html, _ = b.req("GET", "/report?id=1")
    s, _, h = b.req("POST", "/decide", {"id": "1", "decision": "approved", "note": "ok", "csrf": csrf_of(html)})
    assert s == 303 and "ok=" in h["Location"]
    row = store.get(1)
    assert row["status"] == "approved" and row["decided_by"] == "asha"


def test_a_decision_without_the_csrf_value_is_refused(public):
    port, store = public()
    b = Browser(port)
    b.login(APPROVER_KEY)
    for body in ({"id": "1", "decision": "approved"}, {"id": "1", "decision": "approved", "csrf": "guess"}):
        s, html, _ = b.req("POST", "/decide", body)
        assert s == 403 and "did not come from this site" in html
    assert store.get(1)["status"] == "pending"
    assert any("CSRF" in a["action"] for a in store.audit(10))


def test_csrf_value_of_one_user_does_not_work_for_another(public):
    port, store = public()
    a, v = Browser(port), Browser(port)
    a.login(APPROVER_KEY); v.login(VIEWER_KEY)
    _, html, _ = a.req("GET", "/report?id=1")
    s, _, _ = v.req("POST", "/decide", {"id": "1", "decision": "approved", "csrf": csrf_of(html)})
    assert s == 403 and store.get(1)["status"] == "pending"


def test_a_viewer_can_read_but_not_decide(public):
    port, store = public()
    b = Browser(port)
    b.login(VIEWER_KEY)
    _, html, _ = b.req("GET", "/report?id=1")
    s, page, _ = b.req("POST", "/decide", {"id": "1", "decision": "approved", "csrf": csrf_of(html)})
    assert s == 403 and "view reports but not approve" in page and store.get(1)["status"] == "pending"


def test_a_decision_with_no_session_is_sent_to_login_and_changes_nothing(public):
    port, store = public()
    s, _, h = Browser(port).req("POST", "/decide", {"id": "1", "decision": "approved", "csrf": "x"})
    assert s == 303 and h["Location"] == "/login" and store.get(1)["status"] == "pending"


def test_sign_out_ends_the_session(public):
    port, _ = public()
    b = Browser(port)
    b.login(APPROVER_KEY)
    _, html, _ = b.req("GET", "/")
    old_cookie = b.cookie
    s, _, h = b.req("POST", "/logout", {"csrf": csrf_of(html)})
    assert s == 303 and h["Location"] == "/login"
    b.cookie = old_cookie                                             # replaying the old cookie no longer works
    assert b.req("GET", "/")[0] == 303


def test_session_expires(public):
    clock = [1000.0]
    port, _ = public(sessions=Sessions(ttl_s=60, clock=lambda: clock[0]))
    b = Browser(port)
    b.login(APPROVER_KEY)
    assert b.req("GET", "/")[0] == 200
    clock[0] += 61
    assert b.req("GET", "/")[0] == 303


def test_too_many_wrong_keys_lock_the_address_out_even_for_the_right_key(public):
    port, store = public(limiter=LoginLimiter(max_fails=3, lockout_s=300))
    b = Browser(port)
    for _ in range(3):
        assert b.login("wrong-wrong-wrong-0000")[0] == 403
    s, html, _ = b.login(APPROVER_KEY)
    assert s == 429 and "Too many wrong keys" in html and 'type="password"' not in html


def test_the_forwarded_address_is_used_behind_a_proxy(public):
    port, _ = public(trust_proxy=True, limiter=LoginLimiter(max_fails=2, lockout_s=300))
    b = Browser(port)
    for _ in range(2):
        b.req("POST", "/login", {"key": "bad-bad-bad-bad-bad"}, {"X-Forwarded-For": "6.6.6.6"})
    assert b.req("POST", "/login", {"key": APPROVER_KEY}, {"X-Forwarded-For": "6.6.6.6"})[0] == 429
    assert b.req("POST", "/login", {"key": APPROVER_KEY}, {"X-Forwarded-For": "7.7.7.7"})[0] == 303   # someone else is fine


def test_a_huge_form_is_refused(public):
    port, _ = public()
    b = Browser(port)
    b.login(APPROVER_KEY)
    s, _, _ = b.req("POST", "/decide", {"id": "1", "note": "x" * 50_000})
    assert s == 413


def test_the_banner_is_on_every_page_when_data_is_simulated(public):
    port, _ = public(banner="SIMULATED DATA - demo")
    b = Browser(port)
    b.login(APPROVER_KEY)
    for path in ("/", "/reports", "/report?id=1", "/activity"):
        assert "SIMULATED DATA - demo" in b.req("GET", path)[1]


def test_public_mode_refuses_to_start_without_users():
    with pytest.raises(ValueError):
        make_server(ReportStore(), 0, public=True)


def test_the_files_page_still_only_serves_html_from_docs(public):
    port, _ = public()
    b = Browser(port)
    b.login(APPROVER_KEY)
    assert b.req("GET", "/files/../../etc/passwd.html")[0] in (404, 303)
    assert b.req("GET", "/files/%2e%2e%2fREADME.html")[0] == 404


def test_local_mode_is_unchanged_no_login_page_and_token_links_still_work(tmp_path):
    from agents.users import UserStore  # noqa: F401
    server = make_server(ReportStore(), 0, token="secret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        b = Browser(server.server_address[1])
        assert b.req("GET", "/")[0] == 403 and b.req("GET", "/?token=secret")[0] == 200
        assert b.req("GET", "/login?token=secret")[0] == 404
    finally:
        server.shutdown()


def test_the_demo_feed_adds_simulated_runs_and_survives_errors():
    import threading
    from scripts.dashboard_demo import start_demo_feed
    from tests.fakes import diagnose_generic
    from agents.llm import FakeLLM
    store = ReportStore()
    stop = start_demo_feed(store, 0.05, FakeLLM(diagnose_generic), scenarios=["WTR-01", "NO-SUCH-SCENARIO"])
    import time
    deadline = time.time() + 40
    while time.time() < deadline and len(store.runs(10)) < 2:
        time.sleep(0.2)
    stop.set()
    assert len(store.runs(10)) >= 2                       # runs were recorded; the bad scenario did not kill the thread


def test_the_docker_image_keeps_the_scenario_catalogue_the_simulator_needs():
    """Render crashed at start-up once because .dockerignore removed data/ entirely."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    lines = (root / ".dockerignore").read_text().splitlines()
    assert "!data/factory_scenario_catalogue.xlsx" in lines and (root / "data/factory_scenario_catalogue.xlsx").exists()
    assert ".env" in lines and ".git" in lines                          # secrets and history never enter the image
