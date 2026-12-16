"""Show saved reports to the engineer, with Approve / Reject buttons.

  python -m scripts.serve_reports --db data/reports.db --port 8000
then open http://127.0.0.1:8000   (local only: it listens on 127.0.0.1)
"""
import argparse
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from agents.report_store import ReportStore
from agents.dashboard import render_dashboard
from agents.report_view import render_page
from agents.users import UserStore


def make_server(store: ReportStore, port: int = 8000, token: str = "", users: UserStore | None = None,
                health_file: str | Path | None = None) -> HTTPServer:
    """token: one shared token (simple mode). users: per-person tokens with roles (viewer / approver);
    then decisions are recorded under the user's own name and every decision/refusal is audited.
    GET /health needs no login and says whether the monitor is alive (reads health_file)."""
    def who(token_given: str):
        """-> (name, can_approve) or None if the visitor is not allowed in."""
        if users is not None:
            u = users.check(token_given)
            return (u.name, u.can_approve) if u else None
        if token and token_given != token:
            return None
        return ("", True)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if urlparse(self.path).path == "/health":
                return self._health()
            given = parse_qs(urlparse(self.path).query).get("token", [""])[0]
            if who(given) is None:
                return self.send_error(403, "token required")
            if urlparse(self.path).path == "/dashboard":
                hf = json.loads(Path(health_file).read_text()) if health_file and Path(health_file).exists() else {}
                body = render_dashboard(store.list(), store.runs(30), hf, given).encode()
            else:
                body = render_page(store.list(), given).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _health(self):
            info = {"status": "unknown", "pending_reports": len(store.list("pending"))}
            if health_file and Path(health_file).exists():
                info.update(json.loads(Path(health_file).read_text()))
            body = json.dumps(info).encode()
            self.send_response(200 if info["status"] in ("ok", "unknown") else 503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/decide":
                return self.send_error(404)
            form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
            get = lambda k: form.get(k, [""])[0]
            person = who(get("token"))
            if person is None:
                store.log("unknown", "refused: bad token", None)
                return self.send_error(403, "token required")
            name, can_approve = person
            if not can_approve:
                store.log(name, "refused: viewer tried to decide", None)
                return self.send_error(403, "your role may not approve or reject")
            try:
                rid = int(get("id"))
                store.decide(rid, get("decision"), name or get("by"), get("note"))
                store.log(name or get("by"), get("decision"), rid, get("note"))
            except (ValueError, KeyError) as err:
                return self.send_error(400, str(err))
            self.send_response(303)
            self.send_header("Location", "/?token=" + get("token") if get("token") else "/")
            self.end_headers()

        def log_message(self, *args):
            pass

    return HTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/reports.db")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--token", default="", help="optional shared access token (or set REPORTS_TOKEN)")
    ap.add_argument("--users", default="", help="users file (see scripts/add_user.py): per-person tokens and roles")
    ap.add_argument("--health", default="data/health.json", help="health file written by the monitor")
    args = ap.parse_args()
    token = args.token or os.environ.get("REPORTS_TOKEN", "")
    print(f"Dashboard at http://127.0.0.1:{args.port}/dashboard" + (f"?token={token}" if token else ""))
    print(f"Reports at http://127.0.0.1:{args.port}/" + (f"?token={token}" if token else "") + "  (Ctrl+C to stop)")
    make_server(ReportStore(args.db), args.port, token, UserStore(args.users) if args.users else None,
                args.health).serve_forever()
