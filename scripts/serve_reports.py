"""The Factory Infrastructure AI website (local).

  python -m scripts.serve_reports --db data/reports.db            # then open http://127.0.0.1:8765/
  python -m scripts.serve_reports --users data/users.json         # per-person logins (see scripts/add_user.py)

Pages:   /            dashboard (green = good, red = open alerts)
         /reports     all reports, filter by system or status;  /report?id=N one report + Approve / Reject
         /activity    who decided what, and refused attempts (audit log)
         /files       AI check results and other generated pages from docs/
         /health      JSON status of the monitor (no login)
It listens on 127.0.0.1 only: reachable from this computer, not from the internet.
"""
import argparse
import json
import os
import re
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from agents.dashboard import render_dashboard
from agents.report_store import ReportStore
from agents.dashboard_parts import overall
from agents.report_view import render_activity, render_detail, render_error, render_page
from agents.ui import e, link, page, when
from agents.users import UserStore

DOCS = Path(__file__).resolve().parent.parent / "docs"
def _epoch(iso: str) -> float:
    from datetime import datetime, timezone
    t = datetime.fromisoformat(iso)
    return (t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t).timestamp()


_SAFE_NAME = re.compile(r"^[\w.-]+\.html$")


def make_server(store: ReportStore, port: int = 8765, token: str = "", users: UserStore | None = None,
                health_file: str | Path | None = None, docs: Path = DOCS, notifier=None) -> ThreadingHTTPServer:
    """token: one shared token (simple mode). users: per-person tokens with roles (viewer / approver);
    then decisions are recorded under the user's own name and every decision/refusal is audited."""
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
        def _send(self, body: str, status: int = 200, ctype: str = "text/html; charset=utf-8"):
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _fail(self, status: int, title: str, message: str, tok: str = "", back: str = "/reports"):
            self._send(render_error(title, message, tok, back), status)

        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path == "/health":
                info = {"status": "unknown", "pending_reports": len(store.list("pending"))}
                info.update(health())
                return self._send(json.dumps(info), 200 if info["status"] in ("ok", "unknown") else 503, "application/json")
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
            if self.path != "/decide":
                return self._fail(404, "Page not found", "Nothing to do here.")
            form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
            get = lambda k: form.get(k, [""])[0]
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
            self.send_response(303)
            self.send_header("Location", link("/report", tok, id=rid, ok=f"Report {rid} marked {get('decision')}."))
            self.end_headers()

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/reports.db")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--token", default="", help="optional shared access token (or set REPORTS_TOKEN)")
    ap.add_argument("--users", default="", help="users file (see scripts/add_user.py): per-person tokens and roles")
    ap.add_argument("--health", default="data/health.json", help="health file written by the monitor")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    token = args.token or os.environ.get("REPORTS_TOKEN", "")
    url = f"http://127.0.0.1:{args.port}/" + (f"?token={token}" if token else "")
    from agents.notify import notifier_from_env
    server = make_server(ReportStore(args.db), args.port, token, UserStore(args.users) if args.users else None, args.health,
                         notifier=notifier_from_env(os.environ))
    print(f"Website running at {url}   (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    server.serve_forever()
