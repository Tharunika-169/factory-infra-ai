"""Turns saved reports into a simple web page for the engineer (everything is HTML-escaped)."""
from html import escape as e

_STYLE = """body{font:15px/1.5 system-ui,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#1c2330}
.card{border:1px solid #d9dee7;border-radius:10px;padding:14px 18px;margin:14px 0}
.tag{font-size:12px;font-weight:700;padding:2px 8px;border-radius:99px;background:#eceff4;margin-right:6px}
.pending{background:#fdf1dc}.approved{background:#e3f6ea}.rejected{background:#fde8e8}.warn{background:#fde8e8}
pre{background:#f6f7f9;padding:8px;border-radius:6px;white-space:pre-wrap}form{display:inline-block;margin-right:8px}
input{padding:4px}button{padding:4px 10px}"""


def render_page(rows: list[dict], token: str = "", static: bool = False) -> str:
    """static=True: a read-only page for a file (no Approve/Reject forms, which need the server)."""
    cards = "\n".join(_card(r, token, static) for r in rows) or "<p>No reports yet.</p>"
    pending = sum(r["status"] == "pending" for r in rows)
    return (f"<!doctype html><meta charset=utf-8><title>Factory reports</title><style>{_STYLE}</style>"
            f"<p><a href=\"/dashboard{'?token=' + token if token else ''}\">&larr; Dashboard</a></p><h1>Factory incident reports</h1><p>{pending} waiting for a decision, {len(rows)} in total. "
            f"The AI only recommends; nothing happens until an engineer decides.</p>{cards}")


def _card(r: dict, token: str = "", static: bool = False) -> str:
    steps = "".join(f"<li>{e(s)}</li>" for s in r["steps"])
    warns = "".join(f'<p><span class="tag warn">check</span>{e(w)}</p>' for w in r["warnings"])
    llm = "" if r["llm_ok"] else '<span class="tag warn">LLM unavailable, facts only</span>'
    if static:
        decided = ""
    else:
        decided = (f"<p><b>{e(r['status'])}</b> by {e(r['decided_by'] or '')} at {e(r['decided_at'] or '')}"
                   f" {e(r['note'] or '')}</p>") if r["status"] != "pending" else (
            f'<form method=post action=/decide><input type=hidden name=id value="{r["id"]}">'
        f'<input type=hidden name=token value="{e(token)}">'
        '<input name=by placeholder="your name (if not signed in)"> <input name=note placeholder="note (optional)">'
        '<button name=decision value=approved>Approve</button> '
        '<button name=decision value=rejected>Reject</button></form>')
    return (f'<div class=card><span class="tag {e(r["status"])}">{e(r["status"])}</span>'
            f'<span class=tag>{e(r["reason"])}</span><span class=tag>{e(r["system"])}</span>{llm}'
            f'<h3>{e(r["problem"])}</h3><p><b>Where:</b> {e(r["location"])}<br>'
            f'<b>Likely cause:</b> {e(r["root_cause"])}<br><small>{e(r["incident_id"])} v{r["version"]} '
            f'&middot; {e(r["created_at"])}</small></p>{warns}<b>Recommended steps</b><ol>{steps}</ol>'
            f'<details><summary>Evidence and runbooks</summary><pre>{e(r["evidence"])}</pre>'
            f'<p>Runbooks: {e(", ".join(r["runbooks"]))}</p></details>{decided}</div>')
