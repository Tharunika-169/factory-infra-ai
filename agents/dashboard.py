"""The dashboard (home page): is the factory OK? Green = good, red = needs an engineer.

    GREEN banner  = nothing is waiting for an engineer and data is flowing
    RED banner    = at least one open alert (a report nobody has approved/rejected yet)
    AMBER banner  = the data stopped (a silent feed looks fine, so it is called out)
Tiles and alert cards are links: click a system to see its reports, click an alert to review it.
"""
from datetime import datetime, timezone
from html import escape as e

from agents.dashboard_parts import SYSTEMS
from agents.ui import link, page


def _ago(iso: str | None) -> str:
    if not iso:
        return "running..."
    when = datetime.fromisoformat(iso)
    if when.tzinfo is None:                      # a simulated clock: show it as written, "ago" makes no sense
        return when.strftime("%Y-%m-%d %H:%M") + " (data time)"
    secs = (datetime.now(timezone.utc) - when).total_seconds()
    return f"{int(secs)} s ago" if secs < 120 else f"{int(secs // 60)} min ago" if secs < 7200 else f"{int(secs // 3600)} h ago"


def render_dashboard(reports: list[dict], runs: list[dict], health: dict | None = None,
                     token: str = "", refresh_s: int = 5, user: str = "") -> str:
    health = health or {}
    open_alerts = [r for r in reports if r["status"] == "pending"]
    stalled = health.get("status") == "stalled"
    by_system: dict[str, list[dict]] = {}
    for r in open_alerts:
        by_system.setdefault(r["system"], []).append(r)

    if open_alerts:
        n = len(open_alerts)
        banner = (f'<div class="banner red"><div class="icon">&#9888;</div><div><div class="t">{n} OPEN ALERT{"S" if n != 1 else ""}</div>'
                  f'<div class="s">Waiting for an engineer to approve or reject. Affected: {e(", ".join(sorted(by_system)))}</div></div></div>')
    elif stalled:
        banner = ('<div class="banner amber"><div class="icon">&#9888;</div><div><div class="t">NO NEW DATA</div>'
                  '<div class="s">The monitor has not received readings for a while. A quiet system looks fine, so check the feed.</div></div></div>')
    else:
        banner = ('<div class="banner green"><div class="icon">&#10004;</div><div><div class="t">EVERYTHING IS GOOD</div>'
                  '<div class="s">No open alerts. All systems are normal.</div></div></div>')

    systems = SYSTEMS + sorted(set(by_system) - set(SYSTEMS))
    ok_systems = sum(1 for s in systems if s not in by_system)
    failed = sum(1 for r in runs if r["note"].startswith("failed"))
    kpis = (f'<div class="kpis"><div class="kpi {"red" if open_alerts else "green"}"><b>{len(open_alerts)}</b><span>Open alerts</span></div>'
            f'<div class="kpi"><b>{ok_systems}/{len(systems)}</b><span>Systems OK</span></div>'
            f'<div class="kpi"><b>{len(runs)}</b><span>Recent runs{f" ({failed} failed)" if failed else ""}</span></div>'
            f'<div class="kpi"><b>{e(str(health.get("status", "n/a")))}</b><span>Monitor</span></div></div>')

    tiles = ""
    for system in systems:
        n = len(by_system.get(system, []))
        href = link("/reports", token, system=system, status="pending" if n else "")
        tiles += (f'<a class="tile {"red" if n else "green"}" href="{e(href)}">{e(system)}'
                  f'<small>{f"{n} open alert" + ("s" if n != 1 else "") if n else "OK, no open alerts"}</small></a>')

    alerts = "".join(
        f'<a class="alert" href="{e(link("/report", token, id=r["id"]))}"><span class="go">Review &rarr;</span>'
        f'<span class="chip sys">{e(r["system"])}</span><span class="chip">{e(r["reason"])}</span>'
        f'<span class="muted">{e(_ago(r["created_at"]))}</span><h3>{e(r["problem"])}</h3>'
        f'<b>Where:</b> {e(r["location"])}<br><b>Likely cause:</b> {e(r["root_cause"])}</a>' for r in open_alerts) or \
        '<div class="card" style="color:var(--green);font-weight:600">&#10004; No open alerts.</div>'

    rows = ""
    for run in runs:
        failed_run = run["note"].startswith("failed")
        if failed_run:
            cls, label, colour = "rfail", "FAILED", "amber"
        elif run["alerts"]:
            cls, label, colour = "ralert", "ALERT", "red"
        else:
            cls, label, colour = "rok", ("OK" if run["finished_at"] else "RUNNING"), "green"
        rows += (f'<tr class="{cls}"><td>#{run["id"]}</td><td>{e(run["source"])}</td><td>{e(run["kind"])}</td>'
                 f'<td>{run["readings"]}</td><td>{run["alerts"]}</td><td>{run["reports"]}</td>'
                 f'<td><span class="pill {colour}">{label}</span> {e(run["note"])}</td><td>{e(_ago(run["finished_at"] or run["started_at"]))}</td></tr>')
    rows = rows or '<tr><td colspan="8" class="muted">No runs yet. Try: python -m scripts.dashboard_demo</td></tr>'

    mon = ""
    if health.get("last_error"):
        mon = f'<div class="flash err">Monitor error: {e(health["last_error"])}</div>'
    body = (f'<h1>Factory status</h1><p class="sub">Live view. Refreshes every {refresh_s} s.</p>{banner}{mon}{kpis}'
            f'<h2>Systems</h2><div class="tiles">{tiles}</div><h2>Open alerts</h2>{alerts}<h2>Runs processed</h2>'
            '<table><tr><th>Run</th><th>Source</th><th>Kind</th><th>Readings</th><th>Alerts</th><th>Reports</th>'
            f'<th>Result</th><th>When</th></tr>{rows}</table>')
    return page("Dashboard", body, "dashboard", token, user, refresh_s)
