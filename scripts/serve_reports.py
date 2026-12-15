"""Show saved reports to the engineer, with Approve / Reject buttons.

  python -m scripts.serve_reports --db data/reports.db --port 8000
then open http://127.0.0.1:8000   (local only: it listens on 127.0.0.1)
"""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

from agents.report_store import ReportStore
from agents.report_view import render_page


def make_server(store: ReportStore, port: int = 8000) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = render_page(store.list()).encode()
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
            try:
                store.decide(int(get("id")), get("decision"), get("by"), get("note"))
            except (ValueError, KeyError) as err:
                return self.send_error(400, str(err))
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

        def log_message(self, *args):
            pass

    return HTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/reports.db")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    print(f"Reports at http://127.0.0.1:{args.port}  (Ctrl+C to stop)")
    make_server(ReportStore(args.db), args.port).serve_forever()
