"""Report pages: the list, one report in full (with the Approve / Reject panel), and the activity log.
Everything that comes from data is HTML-escaped."""
from html import escape as e

from agents.dashboard_parts import SYSTEMS, overall
from agents.ui import ICONS, link, page, when

STATUSES = ["pending", "approved", "rejected"]
_TONE = {"pending": "Waiting", "approved": "Approved", "rejected": "Rejected", "superseded": "Covered"}


def decide_form(r: dict, token: str = "", user: str = "", can_approve: bool = True) -> str:
    """The decision panel: the form while pending; who/when/why once decided."""
    if r["status"] != "pending":
        by = e(r["decided_by"] or "")
        note = f'<p><b>Note:</b> {e(r["note"])}</p>' if r["note"] else ""
        return (f'<div class="card decide-card {e(r["status"])}"><h3>Decision</h3><p><span class="chip {e(r["status"])}">{e(r["status"])}</span> '
                f'by <b>{by}</b><br><span class="muted">{e(when(r["decided_at"]))}</span></p>{note}</div>')
    if not can_approve:
        return '<div class="card decide-card"><h3>Decision</h3><p class="muted">Your role can view this report but not approve or reject it.</p></div>'
    name = '' if user else ('<label>Your name</label><input name="by" placeholder="e.g. Asha Rao" required autocomplete="name">')
    return (f'<div class="card decide-card"><h3>Your decision</h3><form class="decide" method="post" action="/decide">'
            f'<input type="hidden" name="id" value="{r["id"]}"><input type="hidden" name="token" value="{e(token)}">{name}'
            '<label>Note (optional)</label><input name="note" placeholder="Why? What did you find?">'
            '<div class="btns"><button class="approve" name="decision" value="approved">Approve</button>'
            '<button class="reject" name="decision" value="rejected">Reject</button></div></form>'
            '<div class="next"><h4>What happens when you decide</h4><ul>'
            '<li><b>Approve:</b> you are recorded as the approver (name, time, note). The incident leaves the open-alert list, '
            'older versions of it are closed, the dashboard goes green for it, and the team is notified if a channel (Slack/e-mail) is set up.</li>'
            '<li><b>Reject:</b> same, and your note is shown to the AI next time a similar problem appears, so it does not repeat the same diagnosis.</li>'
            '<li><b>Neither controls any equipment.</b> The steps are advice; your people carry them out.</li></ul></div></div>')


def _stepper(r: dict) -> str:
    decided = r["status"] in ("approved", "rejected", "superseded")
    third = ("done" if decided else "cur")
    last_cls = "done" if r["status"] == "approved" else "rej" if r["status"] == "rejected" else ""
    def step(cls, n, title, sub):
        return f'<div class="st {cls}"><div class="n">{n}</div><b>{title}</b>{sub}</div>'
    return ('<div class="stepper">' + step("done", "&#10003;", "Detected", e(when(r["created_at"], True)))
            + step("done", "&#10003;", "Diagnosed", "by AI" if r["llm_ok"] else "facts only (no AI)")
            + step(third, "&#10003;" if decided else "3", "Engineer review", "decided" if decided else "waiting for you")
            + step(last_cls, "&#10003;" if r["status"] == "approved" else "&#10006;" if r["status"] == "rejected" else "4",
                   "Closed", e(_TONE.get(r["status"], "")) if decided else "") + '</div>')


def _summary(r: dict, link_title: str = "") -> str:
    warns = "".join(f'<div class="flash err" style="margin:8px 0">&#9888; {e(w)}</div>' for w in r["warnings"])
    llm = "" if r["llm_ok"] else '<span class="chip bad">LLM unavailable, facts only</span>'
    title = f'<a href="{e(link_title)}">{e(r["problem"])}</a>' if link_title else e(r["problem"])
    return (f'<div class="card"><span class="chip {e(r["status"])}">{e(_TONE.get(r["status"], r["status"]))}</span>'
            f'<span class="chip sys">{e(r["system"])}</span><span class="chip">{e(r["reason"])}</span>{llm}'
            f'<h3 style="font-size:19px;margin:10px 0 12px">{title}</h3>'
            f'<dl class="kv"><dt>Where</dt><dd>{e(r["location"])}</dd><dt>Likely cause</dt><dd>{e(r["root_cause"])}</dd>'
            f'<dt>Incident</dt><dd class="muted">{e(r["incident_id"])} &middot; version {r["version"]} &middot; {e(when(r["created_at"]))}</dd></dl>{warns}</div>')


def _steps_and_evidence(r: dict, open_evidence: bool) -> str:
    steps = "".join(f'<li><label><input type="checkbox"> <span>{e(s)}</span></label></li>' for s in r["steps"])
    return (f'<div class="card"><h3>Recommended steps</h3><span class="muted">Advice from the AI. Tick them off as you go (ticks are not saved).</span>'
            f'<ol class="steps">{steps}</ol></div>'
            f'<div class="card"><details{" open" if open_evidence else ""}><summary>Evidence and runbooks used</summary>'
            f'<pre>{e(r["evidence"])}</pre><p class="muted">Runbooks: {e(", ".join(r["runbooks"]))}</p></details></div>')


def _trail(r: dict) -> str:
    if not r.get("trace"):
        return ""
    items = "".join(f"<li>{e(t)}</li>" for t in r["trace"])
    return (f'<div class="card"><h3>Investigation trail</h3><p class="muted">The AI asked for more data while investigating '
            f'(read-only questions, all logged here).</p><ol class="steps">{items}</ol></div>')


def _static_card(r: dict) -> str:
    return _summary(r) + _steps_and_evidence(r, False) + _trail(r)


def render_page(rows: list[dict], token: str = "", static: bool = False, system: str = "", status: str = "",
                user: str = "", can_approve: bool = True, flash: tuple[str, str] | None = None,
                pill: tuple[str, str] | None = None) -> str:
    """The list of reports. system/status filter it. static=True: expanded read-only cards for a saved file."""
    shown = [r for r in rows if (not system or r["system"] == system) and (not status or r["status"] == status)]
    pending = sum(r["status"] == "pending" for r in rows)
    note = f'<div class="flash {flash[0]}">{e(flash[1])}</div>' if flash else ""
    if static:
        cards = "\n".join(_static_card(r) for r in shown) or '<div class="card muted">No reports match.</div>'
        return page("Reports", f'{note}{cards}', "reports", token, user)
    seg = (f'<a class="{"" if status else "on"}" href="{e(link("/reports", token, system=system))}">All ({len(rows)})</a>'
           + "".join(f'<a class="{"on" if status == s else ""}" href="{e(link("/reports", token, system=system, status=s))}">'
                     f'{s.title()} ({sum(r["status"] == s for r in rows)})</a>' for s in STATUSES))
    systems = "".join(f'<a class="{"on" if system == s else ""}" href="{e(link("/reports", token, system=("" if system == s else s), status=status))}">'
                      f'{ICONS.get(s, "")} {e(s)}</a>' for s in sorted({r["system"] for r in rows}))
    trs = ""
    for r in shown:
        href = e(link("/report", token, id=r["id"]))
        nollm = "" if r["llm_ok"] else ' <span class="chip bad">LLM unavailable</span>'
        trs += (f'<tr class="row" data-href="{href}"><td><span class="chip {e(r["status"])}">{e(_TONE.get(r["status"], r["status"]))}</span></td>'
                f'<td><span class="chip sys">{e(r["system"])}</span></td><td><a href="{href}"><b>{e(r["problem"])}</b></a>{nollm}'
                f'<div class="muted">{e(r["location"])}</div></td><td class="muted">{e(r["root_cause"][:90])}</td>'
                f'<td class="muted">{e(when(r["created_at"], True))}</td></tr>')
    table = (f'<table class="rows"><tr><th>Status</th><th>System</th><th>Problem and place</th><th>Likely cause</th><th>When</th></tr>{trs}</table>'
             if shown else '<div class="card muted">No reports match.</div>')
    body = (f'{note}<p class="sub">{pending} waiting for a decision, {len(rows)} in total'
            f'{f" &middot; filtered by {e(system or status)}" if system or status else ""}. Click a row to open it.</p>'
            f'<div class="toolbar"><div class="seg">{seg}</div><input id="q" class="search" placeholder="Search these reports..."></div>'
            f'<div class="toolbar"><div class="sel">{systems}</div></div>{table}')
    return page("Reports", body, "reports", token, user, status=pill or overall(rows))


def render_detail(r: dict, token: str = "", user: str = "", can_approve: bool = True, flash: tuple[str, str] | None = None,
                  versions: list[dict] | None = None, audit: list[dict] | None = None, pill: tuple[str, str] | None = None) -> str:
    note = f'<div class="flash {flash[0]}">{e(flash[1])}</div>' if flash else ""
    crumbs = (f'<p class="crumbs"><a href="{e(link("/", token))}">Dashboard</a> / <a href="{e(link("/reports", token, system=r["system"]))}">'
              f'{e(r["system"])}</a> / report {r["id"]}</p>')
    newer = [v for v in (versions or []) if v["id"] > r["id"]]
    warn = (f'<div class="flash err">A newer version of this incident exists: '
            f'<a href="{e(link("/report", token, id=newer[0]["id"]))}">open report {newer[0]["id"]}</a>.</div>') if newer else ""
    hist = ""
    if versions and len(versions) > 1:
        hist = ('<div class="card"><h3>All versions of this incident</h3><table>' + "".join(
            f'<tr><td><a href="{e(link("/report", token, id=v["id"]))}">#{v["id"]}</a></td><td>v{v["version"]}</td><td>{e(v["reason"])}</td>'
            f'<td><span class="chip {e(v["status"])}">{e(v["status"])}</span></td><td class="muted">{e(when(v["created_at"], True))}</td></tr>'
            for v in versions) + '</table></div>')
    trail = ""
    if audit:
        trail = ('<div class="card"><h3>Audit trail</h3><ul class="timeline">' + "".join(
            f'<li><b>{e(a["who"])}</b> {e(a["action"])}<small>{e(when(a["at"]))}{" &middot; " + e(a["detail"]) if a["detail"] else ""}</small></li>'
            for a in audit) + '</ul></div>')
    left = f'{_stepper(r)}{warn}{_summary(r)}{_steps_and_evidence(r, True)}{_trail(r)}{hist}'
    right = f'<div class="side-sticky">{decide_form(r, token, user, can_approve)}{trail}</div>'
    return page(f'Report {r["id"]}', f'{crumbs}{note}<div class="detail"><div>{left}</div>{right}</div>', "reports", token, user,
                status=pill or ("amber", "Reviewing"), subtitle=r["problem"][:60])


def render_activity(events: list[dict], token: str = "", user: str = "", pill: tuple[str, str] | None = None) -> str:
    rows = ""
    for a in events:
        rid = a.get("report_id")
        target = f'<a href="{e(link("/report", token, id=rid))}">report {rid}</a>' if rid else ""
        rows += (f'<tr><td class="muted">{e(a["when"])}</td><td><b>{e(a["who"])}</b></td><td>{e(a["action"])}</td>'
                 f'<td>{target}</td><td class="muted">{e(a["detail"])}</td></tr>')
    rows = rows or '<tr><td colspan="5" class="muted">No activity yet.</td></tr>'
    return page("Activity", '<p class="sub">Every decision and every refused attempt, newest first. This cannot be edited from the website.</p>'
                f'<table><tr><th>When</th><th>Who</th><th>What</th><th>Report</th><th>Detail</th></tr>{rows}</table>',
                "activity", token, user, status=pill or ("green", "All systems normal"))


def render_error(title: str, message: str, token: str = "", back: str = "/reports") -> str:
    return page(title, f'<div class="flash err"><b>{e(title)}</b><br>{e(message)}</div>'
                f'<p><a href="{e(link(back, token))}">&larr; Go back</a></p>', "reports", token)
