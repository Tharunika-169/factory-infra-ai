"""Report pages: the list (with filters), one report in full, and the Approve / Reject form.
Everything that comes from data is HTML-escaped."""
from html import escape as e

from agents.dashboard_parts import SYSTEMS
from agents.ui import link, page

STATUSES = ["pending", "approved", "rejected"]


def decide_form(r: dict, token: str = "", user: str = "", can_approve: bool = True) -> str:
    if r["status"] != "pending":
        who = e(r["decided_by"] or "")
        return (f'<p><span class="chip {e(r["status"])}">{e(r["status"])}</span> by <b>{who}</b> '
                f'<span class="muted">{e((r["decided_at"] or "")[:16].replace("T", " "))}</span> {e(r["note"] or "")}</p>')
    if not can_approve:
        return '<p class="muted">Your role can view this report but not approve or reject it.</p>'
    name = ('' if user else '<input name="by" placeholder="Your name" required autocomplete="name"> ')
    return (f'<form class="decide" method="post" action="/decide"><input type="hidden" name="id" value="{r["id"]}">'
            f'<input type="hidden" name="token" value="{e(token)}">{name}'
            '<input name="note" placeholder="Note (optional)" size="28"> '
            '<button class="approve" name="decision" value="approved">Approve</button> '
            '<button class="reject" name="decision" value="rejected">Reject</button></form>')


def _body(r: dict, token: str, static: bool, user: str, can_approve: bool, full: bool) -> str:
    steps = "".join(f"<li>{e(s)}</li>" for s in r["steps"])
    warns = "".join(f'<p><span class="chip bad">check</span> {e(w)}</p>' for w in r["warnings"])
    llm = "" if r["llm_ok"] else '<span class="chip bad">LLM unavailable, facts only</span>'
    form = "" if static else decide_form(r, token, user, can_approve)
    title = f'<a href="{e(link("/report", token, id=r["id"]))}">{e(r["problem"])}</a>' if not (full or static) else e(r["problem"])
    return (f'<div class="card"><span class="chip {e(r["status"])}">{e(r["status"])}</span>'
            f'<span class="chip sys">{e(r["system"])}</span><span class="chip">{e(r["reason"])}</span>{llm}'
            f'<h3 style="margin:8px 0 4px;font-size:17px">{title}</h3>'
            f'<p><b>Where:</b> {e(r["location"])}<br><b>Likely cause:</b> {e(r["root_cause"])}<br>'
            f'<span class="muted">{e(r["incident_id"])} &middot; version {r["version"]} &middot; {e(r["created_at"][:19].replace("T", " "))}</span></p>'
            f'{warns}<b>Recommended steps</b> <span class="muted">(the AI only recommends; nothing happens until an engineer decides)</span>'
            f'<ol class="steps">{steps}</ol><details{" open" if full else ""}><summary>Evidence and runbooks</summary>'
            f'<pre>{e(r["evidence"])}</pre><p>Runbooks: {e(", ".join(r["runbooks"]))}</p></details>{form}</div>')


def render_page(rows: list[dict], token: str = "", static: bool = False, system: str = "", status: str = "",
                user: str = "", can_approve: bool = True, flash: tuple[str, str] | None = None) -> str:
    """The list of reports. system/status filter it; static=True drops the forms (for a saved file)."""
    shown = [r for r in rows if (not system or r["system"] == system) and (not status or r["status"] == status)]
    pending = sum(r["status"] == "pending" for r in rows)
    chips = "".join(f'<a class="{"on" if status == s else ""}" href="{e(link("/reports", token, system=system, status=s))}">'
                    f'{s.title()} ({sum(r["status"] == s for r in rows)})</a>' for s in STATUSES)
    chips = (f'<a class="{"" if status else "on"}" href="{e(link("/reports", token, system=system))}">All ({len(rows)})</a>' + chips)
    systems = "".join(f'<a class="{"on" if system == s else ""}" href="{e(link("/reports", token, system=s, status=status))}">{s}</a>'
                      for s in sorted({r["system"] for r in rows}))
    note = f'<div class="flash {flash[0]}">{e(flash[1])}</div>' if flash else ""
    cards = "\n".join(_body(r, token, static, user, can_approve, False) for r in shown) or \
        '<div class="card muted">No reports match.</div>'
    head = "" if static else f'<div class="filters">{chips}</div><div class="filters">{systems}</div>'
    return page("Reports", f'{note}<h1>Incident reports</h1><p class="sub">{pending} waiting for a decision, {len(rows)} in total'
                f'{f" &middot; filtered: {e(system or status)}" if system or status else ""}.</p>{head}{cards}',
                "reports", token, user)


def render_detail(r: dict, token: str = "", user: str = "", can_approve: bool = True,
                  flash: tuple[str, str] | None = None, versions: list[dict] | None = None) -> str:
    note = f'<div class="flash {flash[0]}">{e(flash[1])}</div>' if flash else ""
    crumbs = (f'<p class="crumbs"><a href="{e(link("/", token))}">Dashboard</a> / '
              f'<a href="{e(link("/reports", token, system=r["system"]))}">{e(r["system"])}</a> / report {r["id"]}</p>')
    newer = [v for v in (versions or []) if v["id"] > r["id"]]
    warn = (f'<div class="flash err">A newer version of this incident exists: '
            f'<a href="{e(link("/report", token, id=newer[0]["id"]))}">open report {newer[0]["id"]}</a>.</div>') if newer else ""
    history = "".join(f'<tr><td><a href="{e(link("/report", token, id=v["id"]))}">#{v["id"]}</a></td><td>v{v["version"]}</td>'
                      f'<td>{e(v["reason"])}</td><td><span class="chip {e(v["status"])}">{e(v["status"])}</span></td>'
                      f'<td>{e(v["created_at"][:19].replace("T", " "))}</td></tr>' for v in (versions or []) if len(versions or []) > 1)
    history = (f'<h2>All versions of this incident</h2><table><tr><th>Report</th><th>Version</th><th>Reason</th><th>Status</th>'
               f'<th>Created</th></tr>{history}</table>') if history else ""
    return page(f'Report {r["id"]}', f'{crumbs}{note}{warn}{_body(r, token, False, user, can_approve, True)}{history}',
                "reports", token, user)


def render_error(title: str, message: str, token: str = "", back: str = "/reports") -> str:
    return page(title, f'<div class="flash err"><b>{e(title)}</b><br>{e(message)}</div>'
                f'<p><a href="{e(link(back, token))}">&larr; Go back</a></p>', "reports", token)
