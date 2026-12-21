"""The Factory Infrastructure AI website (local).

  python -m scripts.serve_reports --db data/reports.db            # then open http://127.0.0.1:8765/
  python -m scripts.serve_reports --users data/users.json         # per-person logins (see scripts/add_user.py)

Pages:   /            dashboard (green = good, red = open alerts)
         /reports     all reports, filter by system or status;  /report?id=N one report + Approve / Reject
         /activity    who decided what, and refused attempts (audit log)
         /files       AI check results and other generated pages from docs/
         /health      JSON status of the monitor (no login)
It listens on 127.0.0.1 only: reachable from this computer, not from the internet.

  python -m scripts.serve_reports --public     # the PUBLIC site (see docs/DEPLOY.md): sign-in page, session cookie, CSRF
"""
import argparse
import hmac
import json
import os
import re
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from agents.dashboard import render_dashboard
from agents.report_store import ReportStore
from agents.dashboard_parts import overall
from agents.report_view import render_activity, render_detail, render_error, render_page
from agents.auth import LoginLimiter, Sessions
from agents.ui import e, link, login_page, page, when
from agents.users import UserStore

DOCS = Path(__file__).resolve().parent.parent / "docs"
def _epoch(iso: str) -> float:
    from datetime import datetime, timezone
    t = datetime.fromisoformat(iso)
    return (t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t).timestamp()


_SAFE_NAME = re.compile(r"^[\w.-]+\.html$")


MAX_FORM_BYTES = 20_000
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                               "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
}


def make_server(store: ReportStore, port: int = 8765, token: str = "", users: UserStore | None = None,
                health_file: str | Path | None = None, docs: Path = DOCS, notifier=None,
                public: bool = False, host: str = "127.0.0.1", secure_cookie: bool = True, trust_proxy: bool = False,
                banner: str = "", sessions: Sessions | None = None, limiter: LoginLimiter | None = None) -> ThreadingHTTPServer:
    """token: one shared token (simple mode). users: per-person tokens with roles (viewer / approver);
    then decisions are recorded under the user's own name and every decision/refusal is audited.

    public=True (the website on the internet): needs `users`. Visitors sign in on /login with their key; the server
    gives a session cookie (HttpOnly, SameSite=Strict, Secure) and no key ever appears in a URL. Every decision form
    carries a CSRF value. Wrong keys are rate-limited per address. banner: a line shown on every page (e.g. SIMULATED DATA)."""
    if public and users is None:
        raise ValueError("public mode needs users (set FACTORY_USERS or --users)")
    sessions = sessions or Sessions()
    limiter = limiter or LoginLimiter()
    def who(token_given: str):
        """-> (name, can_approve) or None if the visitor is not allowed in."""
        if users is not None:
            u = users.check(token_given)
            return (u.name, u.can_approve) if u else None
        if token and token_given != token:
            return None
        return ("", True)

    def health() -> dict:
        return json.loads(Path(health_file).read_text()) if health_file and Path(health_file).exists() else {}

    class Handler(BaseHTTPRequestHandler):
        csrf = ""          # this visitor's CSRF value (public mode)

        def _send(self, body: str, status: int = 200, ctype: str = "text/html; charset=utf-8", cookie: str = ""):
            if ctype.startswith("text/html"):
                if self.csrf:      # public mode: decision forms carry the CSRF value instead of a token
                    body = body.replace('name="token" value=""', f'name="csrf" value="{self.csrf}"')
                    body = body.replace("</html>", (
                        f'<form method="post" action="/logout" style="position:fixed;right:14px;bottom:12px;margin:0">'
                        f'<input type="hidden" name="csrf" value="{self.csrf}"><button style="border:0;background:none;'
                        f'color:#7a6f69;cursor:pointer;font-size:12px;text-decoration:underline">Sign out</button></form></html>'))
                if banner:
                    body = body.replace("<main>", f'<main><div class="flash" style="margin:0 0 14px;background:#fff6e5;border-color:#e8c97a;'
                                                  f'color:#7a5a10"><b>{e(banner)}</b></div>', 1)
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            if public and secure_cookie:
                self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(data)

        def _redirect(self, where: str, cookie: str = ""):
            self.send_response(303)
            self.send_header("Location", where)
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()

        def _ip(self) -> str:
            if trust_proxy and self.headers.get("X-Forwarded-For"):
                return self.headers["X-Forwarded-For"].split(",")[-1].strip()      # the address our own proxy saw
            return self.client_address[0]

        def _session(self):
            c = SimpleCookie(self.headers.get("Cookie", ""))
            return sessions.get(c["sid"].value) if "sid" in c else None

        def _cookie(self, sid: str, max_age: int) -> str:
            return f"sid={sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}" + ("; Secure" if secure_cookie else "")

        def _login(self, form: dict | None):
            ip = self._ip()
            if form is None:
                return self._send(login_page())
            if limiter.blocked(ip):
                store.log("unknown", "refused: too many wrong keys", None, ip)
                return self._send(login_page("Too many wrong keys. Try again in a few minutes.", locked=True), 429)
            user = users.check(form.get("key", [""])[0])
            if user is None:
                limiter.fail(ip)
                store.log("unknown", "refused: wrong key", None, ip)
                return self._send(login_page("That key is not valid."), 403)
            limiter.ok(ip)
            sid, sess = sessions.create(user)
            store.log(user.name, "signed in", None, ip)
            self._redirect("/", self._cookie(sid, int(sessions.ttl_s)))

        def _fail(self, status: int, title: str, message: str, tok: str = "", back: str = "/reports"):
            self._send(render_error(title, message, tok, back), status)

        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path == "/health":
                info = {"status": "unknown", "pending_reports": len(store.list("pending"))}
                info.update(health())
                return self._send(json.dumps(info), 200 if info["status"] in ("ok", "unknown") else 503, "application/json")
            if public:
                if url.path == "/login":
                    return self._login(None)
                sess = self._session()
                if sess is None:
                    return self._redirect("/login")
                self.csrf = sess.csrf
                tok, person = "", (sess.user.name, sess.user.can_approve)
            else:
                tok = q.get("token", "")
                person = who(tok)
            if person is None:
                return self._send(page("Sign in", '<div class="flash err"><b>Access token needed.</b><br>'
                                       'Open the address with <code>?token=YOUR_TOKEN</code> at the end.</div>'), 403)
            name, can_approve = person
            if url.path in ("/", "/dashboard"):
                allr = store.list()
                events = []
                newest = {r["id"] for r in store.latest()}              # one "new report" line per incident
                for r in allr[:120]:
                    if r["id"] in newest:
                        events.append({"kind": "pending", "id": r["id"], "t": r["created_at"], "when": when(r["created_at"], True),
                                       "text": f'New {r["system"]} report: {r["problem"]}'})
                    if r["status"] in ("approved", "rejected"):
                        events.append({"kind": r["status"], "id": r["id"], "t": r["decided_at"], "when": when(r["decided_at"]),
                                       "text": f'{r["decided_by"]} {r["status"]} "{r["problem"]}"'})
                events.sort(key=lambda ev: _epoch(ev["t"]), reverse=True)
                return self._send(render_dashboard(store.latest(), store.runs(30), health(), tok, user=name, events=events,
                                                   decided_total=sum(r["status"] in ("approved", "rejected") for r in allr)))
            if url.path == "/activity":
                ev = [{"when": when(a["at"]), "who": a["who"], "action": a["action"], "report_id": a["report_id"], "detail": a["detail"] or ""}
                      for a in store.audit(200)]
                return self._send(render_activity(ev, tok, name, overall(store.latest(), health())))
            if url.path == "/reports":
                flash = ("ok", q["ok"]) if q.get("ok") else None
                return self._send(render_page(store.latest(), tok, system=q.get("system", ""), status=q.get("status", ""),
                                              user=name, can_approve=can_approve, flash=flash,
                                              pill=overall(store.latest(), health())))
            if url.path == "/report":
                row = store.get(int(q["id"])) if q.get("id", "").isdigit() else None
                if row is None:
                    return self._fail(404, "Report not found", "There is no report with that number.", tok)
                flash = ("ok", q["ok"]) if q.get("ok") else ("err", q["err"]) if q.get("err") else None
                return self._send(render_detail(row, tok, name, can_approve, flash, store.versions(row["incident_id"]),
                                               store.audit(20, row["id"]), overall(store.latest(), health())))
            if url.path == "/files":
                items = sorted(p.name for p in docs.glob("*.html")) if docs.exists() else []
                rows = "".join(f'<tr><td><a href="{e(link("/files/" + n, tok))}">{e(n)}</a></td></tr>' for n in items)
                return self._send(page("AI checks", '<h1>AI checks and generated pages</h1><p class="sub">Results of testing the AI '
                                       'on the simulated problems, and other pages. Make more with '
                                       '<code>python -m scripts.eval_llm --llm gemma</code> or <code>python -m scripts.make_report_page</code>.</p>'
                                       f'<table><tr><th>Page</th></tr>{rows or "<tr><td class=muted>Nothing yet.</td></tr>"}</table>',
                                       "files", tok, name))
            if url.path.startswith("/files/") and _SAFE_NAME.match(url.path[7:]) and (docs / url.path[7:]).is_file():
                return self._send((docs / url.path[7:]).read_text())
            self._fail(404, "Page not found", "That address does not exist on this site.", tok, "/")

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_FORM_BYTES:
                return self._fail(413, "Too large", "That request is too big.")
            form = parse_qs(self.rfile.read(length).decode(errors="replace"))
            get = lambda k: form.get(k, [""])[0]
            if public and self.path == "/login":
                return self._login(form)
            if self.path not in ("/decide", "/logout"):
                return self._fail(404, "Page not found", "Nothing to do here.")
            if public:
                sess = self._session()
                if sess is None:
                    return self._redirect("/login")
                self.csrf = sess.csrf
                if not hmac.compare_digest(get("csrf"), sess.csrf):
                    store.log(sess.user.name, "refused: missing or wrong CSRF value", None, self._ip())
                    return self._fail(403, "Not allowed", "This form is out of date or did not come from this site. Reload the page and try again.")
                if self.path == "/logout":
                    c = SimpleCookie(self.headers.get("Cookie", ""))
                    sessions.delete(c["sid"].value)
                    return self._redirect("/login", self._cookie("", 0))
                tok, person = "", (sess.user.name, sess.user.can_approve)
            else:
                if self.path != "/decide":
                    return self._fail(404, "Page not found", "Nothing to do here.")
                tok = get("token")
                person = who(tok)
            if person is None:
                store.log("unknown", "refused: bad token", None)
                return self._fail(403, "Not allowed", "Your access token is missing or wrong.")
            name, can_approve = person
            if not can_approve:
                store.log(name, "refused: viewer tried to decide", None)
                return self._fail(403, "Not allowed", "Your role may view reports but not approve or reject them.", tok)
            try:
                rid = int(get("id"))
                who_decides = name or get("by").strip()
                if not who_decides:
                    raise ValueError("Please type your name so the decision can be recorded.")
                store.decide(rid, get("decision"), who_decides, get("note"))
                store.log(who_decides, get("decision"), rid, get("note"))
            except (ValueError, KeyError) as err:
                msg = err.args[0] if err.args else str(err)
                return self._fail(400, "Could not save the decision", str(msg), tok, f"/report?id={get('id')}")
            if notifier is not None:
                try:
                    row = store.get(rid)
                    notifier.send(f"Report {rid} {get('decision')} by {who_decides}",
                                  f"{row['problem']} @ {row['location']} ({row['system']}). Note: {get('note') or '-'}")
                except Exception:
                    pass                           # a broken notification channel must never undo a decision
            self._redirect(link("/report", tok, id=rid, ok=f"Report {rid} marked {get('decision')}."))

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)


def build_public(args) -> tuple:
    """Everything the PUBLIC site needs from the environment (hosting dashboards set these):
    PORT, DATA_DIR (a persistent disk), FACTORY_USERS="name:role:key,..." (keys of 16+ characters)."""
    data = Path(os.environ.get("DATA_DIR", "data"))
    data.mkdir(parents=True, exist_ok=True)
    users = UserStore(args.users or data / "users.json")
    users.bootstrap_from_env(os.environ.get("FACTORY_USERS", ""))
    if not len(users):
        raise SystemExit("No users yet. Set FACTORY_USERS=\"alice:approver:A-LONG-SECRET-KEY,vera:viewer:ANOTHER-LONG-KEY\" (keys 16+ characters).")
    return data, users


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--token", default="", help="optional shared access token (or set REPORTS_TOKEN)")
    ap.add_argument("--users", default="", help="users file (see scripts/add_user.py): per-person tokens and roles")
    ap.add_argument("--health", default="", help="health file written by the monitor")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--public", action="store_true", help="the website on the internet: login page, session cookie, CSRF, HTTPS-only cookie")
    ap.add_argument("--demo-seed", action="store_true", help="if the database is empty, fill it with SIMULATED runs and label every page so")
    args = ap.parse_args()
    from agents.notify import notifier_from_env
    if args.public:
        data, users = build_public(args)
        db, health_file = args.db or str(data / "reports.db"), args.health or str(data / "health.json")
        store = ReportStore(db)
        banner = ""
        if args.demo_seed or os.environ.get("DEMO_SEED") == "1":
            banner = "SIMULATED DATA - this is a demonstration. No real factory is connected."
            try:                                   # a problem while filling the demo must never stop the website starting
                if not store.list():
                    from agents.llm_choice import make_llm
                    from scripts.dashboard_demo import DEFAULT, fill_demo
                    fill_demo(store, DEFAULT, make_llm("fake")[0])
                every = float(os.environ.get("DEMO_FEED_MIN", "0") or 0)     # minutes between simulated runs (0 = off)
                if every > 0:
                    from agents.llm_choice import make_llm
                    from scripts.dashboard_demo import start_demo_feed
                    start_demo_feed(store, every * 60, make_llm("fake")[0])
            except Exception as err:
                print(f"demo data could not be created ({type(err).__name__}: {err}); the website starts empty", flush=True)
        port = int(os.environ.get("PORT", args.port))
        server = make_server(store, port, users=users, health_file=health_file, notifier=notifier_from_env(os.environ),
                             public=True, host="0.0.0.0", secure_cookie=os.environ.get("INSECURE_COOKIE") != "1",
                             trust_proxy=True, banner=banner)
        print(f"PUBLIC website on port {port}, {len(users)} user(s), data in {data}", flush=True)
        server.serve_forever()
        raise SystemExit
    token = args.token or os.environ.get("REPORTS_TOKEN", "")
    url = f"http://127.0.0.1:{args.port}/" + (f"?token={token}" if token else "")
    server = make_server(ReportStore(args.db or "data/reports.db"), args.port, token, UserStore(args.users) if args.users else None,
                         args.health or "data/health.json", notifier=notifier_from_env(os.environ))
    print(f"Website running at {url}   (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    server.serve_forever()
