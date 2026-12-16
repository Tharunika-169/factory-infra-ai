"""The dashboard (home page): is the factory OK? Green = good, red = needs an engineer, amber = data stopped.
Tiles, alert cards and activity items are links: click a system to see its reports, an alert to review it."""
from html import escape as e

from agents.dashboard_parts import SYSTEMS, overall
from agents.ui import ICONS, link, page, ring, when


def _feed(events: list[dict]) -> str:
    items = ""
    for ev in events[:9]:
        icon = {"approved": "&#10004;", "rejected": "&#10006;"}.get(ev["kind"], "&#9888;")
        href = e(link("/report", ev.get("token", ""), id=ev["id"]))
        items += (f'<li><div class="dot {ev["kind"]}">{icon}</div><div><a href="{href}">{e(ev["text"])}</a>'
                  f'<small>{e(ev["when"])}</small></div></li>')
    return f'<ul class="feed">{items}</ul>' if items else '<p class="muted">Nothing yet.</p>'


def _chart(runs: list[dict]) -> str:
    bars = ""
    peak = max([r["alerts"] for r in runs] + [1])
    for r in reversed(runs[:24]):
        failed = r["note"].startswith("failed")
        cls = "a" if failed else "r" if r["alerts"] else ""
        h = 100 if failed else max(8, int(100 * r["alerts"] / peak)) if r["alerts"] else 8
        bars += f'<i class="{cls}" style="height:{h}%" title="#{r["id"]} {e(r["source"])}: {r["alerts"]} alerts"></i>'
    return f'<div class="chart">{bars}</div><small class="muted">Last {min(len(runs), 24)} runs: green = nothing found, red = alerts, amber = failed</small>'


def render_dashboard(reports: list[dict], runs: list[dict], health: dict | None = None,
                     token: str = "", refresh_s: int = 5, user: str = "", events: list[dict] | None = None,
                     decided_total: int = 0) -> str:
    health = health or {}
    open_alerts = [r for r in reports if r["status"] == "pending"]
    by_system: dict[str, list[dict]] = {}
    for r in open_alerts:
        by_system.setdefault(r["system"], []).append(r)
    systems = SYSTEMS + sorted(set(by_system) - set(SYSTEMS))
    ok_systems = sum(1 for s in systems if s not in by_system)
    colour, words = overall(reports, health)

    if open_alerts:
        n = len(open_alerts)
        hero = ('red', "&#9888; " + f'{n} OPEN ALERT{"S" if n != 1 else ""}',
                f'Waiting for an engineer to approve or reject. Affected: {e(", ".join(sorted(by_system)))}.', "#fecaca")
    elif colour == "amber":
        hero = ('amber', "&#9888; NO NEW DATA", "The monitor has not received readings for a while. A quiet system looks fine, so check the feed.", "#fde68a")
    else:
        hero = ('green', "&#10004; EVERYTHING IS GOOD", "No open alerts. Every system is normal and every report has been decided.", "#bbf7d0")
    banner = (f'<div class="hero {hero[0]} banner {hero[0]}"><div class="ring">{ring(ok_systems, len(systems))}<b>{ok_systems}/{len(systems)}</b></div>'
              f'<div><div class="t">{hero[1]}</div><div class="s">{hero[2]}</div></div></div>')

    failed = sum(1 for r in runs if r["note"].startswith("failed"))
    flagged = sum(1 for r in runs if r["alerts"])
    kpis = (f'<div class="kpis"><div class="kpi {"red" if open_alerts else "green"}"><b>{len(open_alerts)}</b><span>Open alerts</span></div>'
            f'<div class="kpi green"><b>{ok_systems}/{len(systems)}</b><span>Systems OK</span></div>'
            f'<div class="kpi blue"><b>{len(runs)}</b><span>Recent runs &middot; {flagged} with alerts{f", {failed} failed" if failed else ""}</span></div>'
            f'<div class="kpi {"amber" if health.get("status") in ("stalled", "degraded") else "blue"}"><b>{decided_total}</b><span>Decisions made &middot; monitor {e(str(health.get("status", "n/a")))}</span></div></div>')

    tiles = ""
    for system in systems:
        n = len(by_system.get(system, []))
        href = link("/reports", token, system=system, status="pending" if n else "")
        label = f"{n} open alert{'s' if n != 1 else ''}" if n else "All good"
        tiles += (f'<a class="tile {"red" if n else "green"}" href="{e(href)}"><div class="ic">{ICONS.get(system, "&#9679;")}</div>'
                  f'<div><b>{e(system)}</b><small>{label}</small></div><span class="dot"></span></a>')

    alerts = "".join(
        f'<a class="alert" href="{e(link("/report", token, id=r["id"]))}"><span class="go">Review &rarr;</span>'
        f'<span class="chip sys">{e(r["system"])}</span><span class="chip">{e(r["reason"])}</span>'
        f'<span class="muted">{e(when(r["created_at"]))}</span><h3>{e(r["problem"])}</h3>'
        f'<div><b>Where:</b> {e(r["location"])}</div><div class="muted"><b>Likely cause:</b> {e(r["root_cause"])}</div></a>'
        for r in open_alerts) or '<div class="card" style="color:var(--green-d);font-weight:650">&#10004; No open alerts. Nothing needs your attention.</div>'

    rows = ""
    for run in runs[:12]:
        failed_run = run["note"].startswith("failed")
        if failed_run:
            cls, label, tone = "rfail", "FAILED", "amber"
        elif run["alerts"]:
            cls, label, tone = "ralert", "ALERT", "red"
        else:
            cls, label, tone = "rok", ("OK" if run["finished_at"] else "RUNNING"), "green"
        rows += (f'<tr class="{cls}"><td>#{run["id"]}</td><td>{e(run["source"])}</td><td>{e(run["kind"])}</td>'
                 f'<td>{run["readings"]:,}</td><td>{run["alerts"]}</td><td>{run["reports"]}</td>'
                 f'<td><span class="pill {tone}">{label}</span> {e(run["note"])}</td><td class="muted">{e(when(run["finished_at"] or run["started_at"], True))}</td></tr>')
    rows = rows or '<tr><td colspan="8" class="muted">No runs yet. Try: python -m scripts.dashboard_demo</td></tr>'

    mon = f'<div class="flash err">Monitor error: {e(health["last_error"])}</div>' if health.get("last_error") else ""
    for ev in events or []:
        ev["token"] = token
    body = (f'{banner}{mon}{kpis}<h2>Systems</h2><div class="tiles">{tiles}</div>'
            f'<div class="grid2"><div><h2>Open alerts</h2>{alerts}</div><div><h2>Recent activity</h2><div class="card">{_feed(events or [])}</div>'
            f'<h2>Alerts per run</h2><div class="card">{_chart(runs)}</div></div></div>'
            '<h2>Runs processed</h2><table><tr><th>Run</th><th>Source</th><th>Kind</th><th>Readings</th><th>Alerts</th><th>Reports</th>'
            f'<th>Result</th><th>When</th></tr>{rows}</table>')
    return page("Dashboard", body, "dashboard", token, user, refresh_s, (colour, words), f"refreshes every {refresh_s} s")
