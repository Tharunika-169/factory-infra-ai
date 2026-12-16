"""The dashboard: one page that says, in colour, whether the factory is OK.

    GREEN banner  = nothing is waiting for an engineer, data is flowing
    RED banner    = at least one open alert (a report nobody has approved/rejected yet) or the data stopped
    one tile per system (green / red), the open alerts in red, and every run that was processed.

Open = a report still 'pending'. When an engineer approves or rejects it, it turns green again.
The page refreshes itself every few seconds.
"""
from datetime import datetime, timezone
from html import escape as e

SYSTEMS = ["water", "electricity", "temperature", "machinery", "utilities", "safety", "effluent",
           "quality", "monitoring", "cross-system"]

_STYLE = """body{font:15px/1.5 system-ui,sans-serif;margin:0;color:#1c2330;background:#f4f6f9}
main{max-width:1000px;margin:0 auto;padding:16px}
.banner{color:#fff;border-radius:12px;padding:18px 24px;margin:16px 0;font-size:24px;font-weight:700}
.banner small{display:block;font-size:14px;font-weight:400;opacity:.95}
.green{background:#1e8e3e}.red{background:#d93025}.amber{background:#b06000}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.tile{color:#fff;border-radius:10px;padding:12px 14px;font-weight:600}.tile small{display:block;font-weight:400}
.alert{background:#fff;border-left:8px solid #d93025;border-radius:8px;padding:10px 16px;margin:10px 0;box-shadow:0 1px 3px #0002}
.alert b.sys{color:#d93025;text-transform:uppercase;font-size:12px}
table{border-collapse:collapse;width:100%;background:#fff;border-radius:8px;overflow:hidden}
td,th{padding:6px 10px;text-align:left;border-bottom:1px solid #e3e7ee}
tr.rok td:first-child{border-left:8px solid #1e8e3e}tr.ralert td:first-child{border-left:8px solid #d93025}
tr.rfail td:first-child{border-left:8px solid #b06000}.pill{color:#fff;border-radius:99px;padding:1px 10px;font-size:12px;font-weight:700}
h2{margin:26px 0 6px}nav a{margin-right:14px}"""


def _ago(iso: str | None) -> str:
    if not iso:
        return "running..."
    when = datetime.fromisoformat(iso)
    if when.tzinfo is None:                      # a simulated clock: show it as written, "ago" makes no sense
        return when.strftime("%Y-%m-%d %H:%M (data time)")
    secs = (datetime.now(timezone.utc) - when).total_seconds()
    return f"{int(secs)} s ago" if secs < 120 else f"{int(secs // 60)} min ago" if secs < 7200 else f"{int(secs // 3600)} h ago"


def render_dashboard(reports: list[dict], runs: list[dict], health: dict | None = None,
                     token: str = "", refresh_s: int = 5) -> str:
    health = health or {}
    open_alerts = [r for r in reports if r["status"] == "pending"]
    stalled = health.get("status") == "stalled"
    by_system: dict[str, list[dict]] = {}
    for r in open_alerts:
        by_system.setdefault(r["system"], []).append(r)

    if open_alerts:
        banner = (f'<div class="banner red">&#9888; {len(open_alerts)} OPEN ALERT{"S" if len(open_alerts) != 1 else ""}'
                  f'<small>Waiting for an engineer to approve or reject. Systems affected: '
                  f'{e(", ".join(sorted(by_system)))}</small></div>')
    elif stalled:
        banner = ('<div class="banner amber">&#9888; NO NEW DATA<small>The monitor has not received readings for a while. '
                  'A quiet system looks fine, so check the feed.</small></div>')
    else:
        banner = ('<div class="banner green">&#10004; EVERYTHING IS GOOD<small>No open alerts. '
                  f'{len(runs)} run(s) shown below.</small></div>')

    tiles = ""
    for system in SYSTEMS + sorted(set(by_system) - set(SYSTEMS)):
        n = len(by_system.get(system, []))
        tiles += (f'<div class="tile {"red" if n else "green"}">{e(system)}'
                  f'<small>{f"{n} open alert" + ("s" if n != 1 else "") if n else "OK"}</small></div>')

    alerts = "".join(
        f'<div class="alert"><b class="sys">{e(r["system"])}</b> &middot; {e(r["reason"])} &middot; {e(_ago(r["created_at"]))}'
        f'<h3 style="margin:2px 0">{e(r["problem"])}</h3><b>Where:</b> {e(r["location"])}<br>'
        f'<b>Likely cause:</b> {e(r["root_cause"])}</div>' for r in open_alerts) or \
        '<p style="color:#1e8e3e;font-weight:600">&#10004; No open alerts.</p>'

    rows = ""
    for run in runs:
        failed = run["note"].startswith("failed")
        cls, label = ("rfail", "FAILED") if failed else ("ralert", "ALERT") if run["alerts"] else ("rok", "OK") \
            if run["finished_at"] else ("rok", "RUNNING")
        colour = {"FAILED": "amber", "ALERT": "red", "OK": "green", "RUNNING": "green"}[label]
        rows += (f'<tr class="{cls}"><td>#{run["id"]}</td><td>{e(run["source"])}</td><td>{e(run["kind"])}</td>'
                 f'<td>{run["readings"]}</td><td>{run["alerts"]}</td><td>{run["reports"]}</td>'
                 f'<td><span class="pill {colour}">{label}</span> {e(run["note"])}</td><td>{e(_ago(run["finished_at"] or run["started_at"]))}</td></tr>')
    rows = rows or '<tr><td colspan=8>No runs yet. Try: python -m scripts.dashboard_demo</td></tr>'

    link = f"/?token={e(token)}" if token else "/"
    mon = ""
    if health:
        mon = (f'<p>Monitor: <b>{e(str(health.get("status", "?")))}</b> &middot; {health.get("readings", 0)} readings '
               f'&middot; {health.get("errors", 0)} errors {e(health.get("last_error", ""))}</p>')
    return (f'<!doctype html><meta charset=utf-8><meta http-equiv=refresh content={refresh_s}>'
            f'<title>Factory dashboard</title><style>{_STYLE}</style><main>'
            f'<nav><b>Dashboard</b> <a href="{link}">All reports (approve / reject)</a></nav>'
            f'{banner}{mon}<h2>Systems</h2><div class="tiles">{tiles}</div>'
            f'<h2>Open alerts</h2>{alerts}<h2>Runs processed</h2>'
            '<table><tr><th>Run</th><th>Source</th><th>Kind</th><th>Readings</th><th>Alerts</th><th>Reports</th>'
            f'<th>Result</th><th>When</th></tr>{rows}</table>'
            f'<p><small>Refreshes every {refresh_s} s. Red = needs an engineer; green = good.</small></p></main>')
