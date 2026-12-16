"""Show saved reports to the engineer, with Approve / Reject buttons.

  python -m scripts.serve_reports --db data/reports.db --port 8000
then open http://127.0.0.1:8000   (local only: it listens on 127.0.0.1)
"""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from agents.report_store import ReportStore
from agents.report_view import render_page


def make_server(store: ReportStore, port: int = 8000, token: str = "") -> HTTPServer:
    """token: if given, the page and the decisions need it (open http://127.0.0.1:PORT/?token=...)."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if token and parse_qs(urlparse(self.path).query).get("token", [""])[0] != token:
                return self.send_error(403, "token required")
            body = render_page(store.list(), token).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/decide":
                return self.send_error(404)
            form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
            get = lambda k: form.get(k, [""])[0]
            if token and get("token") != token:
                return self.send_error(403, "token required")
            try:
                store.decide(int(get("id")), get("decision"), get("by"), get("note"))
            except (ValueError, KeyError) as err:
                return self.send_error(400, str(err))
            self.send_response(303)
            self.send_header("Location", "/?token=" + token if token else "/")
            self.end_headers()

        def log_message(self, *args):
            pass

    return HTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/reports.db")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--token", default="", help="optional access token (or set REPORTS_TOKEN)")
    args = ap.parse_args()
    import os
    token = args.token or os.environ.get("REPORTS_TOKEN", "")
    print(f"Reports at http://127.0.0.1:{args.port}/" + (f"?token={token}" if token else "") + "  (Ctrl+C to stop)")
    make_server(ReportStore(args.db), args.port, token).serve_forever()
