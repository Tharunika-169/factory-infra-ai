"""Shared look for every web page: header, navigation, colours, small helpers."""
from html import escape as e
from urllib.parse import urlencode

CSS = """
:root{--navy:#0f1b2d;--ink:#1c2330;--muted:#667085;--line:#e4e7ec;--bg:#f5f7fa;--card:#fff;
--green:#12805c;--green-bg:#e7f6ef;--red:#c9302c;--red-bg:#fdecea;--amber:#b25e09;--amber-bg:#fff4e0;--blue:#1d4ed8}
*{box-sizing:border-box}body{margin:0;font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
a{color:var(--blue);text-decoration:none}a:hover{text-decoration:underline}
header.top{background:var(--navy);color:#fff;display:flex;align-items:center;gap:28px;padding:0 28px;height:56px;position:sticky;top:0;z-index:5}
header.top .brand{font-weight:700;font-size:16px;letter-spacing:.2px}header.top .brand span{color:#7dd3a8}
header.top nav{display:flex;gap:4px;height:100%}header.top nav a{color:#b8c4d6;padding:0 16px;display:flex;align-items:center;border-bottom:3px solid transparent;font-weight:500}
header.top nav a:hover{color:#fff;text-decoration:none}header.top nav a.on{color:#fff;border-bottom-color:#7dd3a8}
header.top .who{margin-left:auto;color:#b8c4d6;font-size:13px}
main{max-width:1180px;margin:0 auto;padding:24px 28px 48px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:13px;text-transform:uppercase;letter-spacing:.8px;color:var(--muted);margin:30px 0 10px}
.sub{color:var(--muted);margin:0 0 18px}
.banner{display:flex;align-items:center;gap:16px;border-radius:12px;padding:20px 26px;color:#fff;box-shadow:0 2px 8px #0002}
.banner .icon{font-size:34px;line-height:1}.banner .t{font-size:22px;font-weight:700}.banner .s{opacity:.92}
.banner.green{background:linear-gradient(135deg,#12805c,#0d6347)}.banner.red{background:linear-gradient(135deg,#d6382f,#a82420)}
.banner.amber{background:linear-gradient(135deg,#c26a0a,#97500a)}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:16px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px}
.kpi b{display:block;font-size:26px;line-height:1.2}.kpi span{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.6px}
.kpi.red b{color:var(--red)}.kpi.green b{color:var(--green)}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(168px,1fr));gap:12px}
a.tile{display:block;border-radius:10px;padding:14px 16px;color:#fff;font-weight:600;text-transform:capitalize;transition:transform .08s,box-shadow .08s;box-shadow:0 1px 3px #0003}
a.tile:hover{transform:translateY(-2px);box-shadow:0 6px 14px #0003;text-decoration:none}
a.tile small{display:block;font-weight:400;opacity:.92;text-transform:none}a.tile.green{background:var(--green)}a.tile.red{background:var(--red)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin:12px 0;box-shadow:0 1px 2px #1018280d}
a.alert{display:block;color:inherit;background:var(--card);border:1px solid var(--line);border-left:6px solid var(--red);border-radius:10px;padding:12px 18px;margin:10px 0;box-shadow:0 1px 2px #1018280d}
a.alert:hover{box-shadow:0 4px 12px #10182822;text-decoration:none}a.alert h3{margin:2px 0 4px;font-size:16px}a.alert .go{float:right;color:var(--blue);font-weight:600}
.chip{display:inline-block;border-radius:99px;padding:2px 10px;font-size:12px;font-weight:600;margin-right:6px;background:#eef1f6;color:#344054}
.chip.pending{background:var(--amber-bg);color:var(--amber)}.chip.approved,.chip.ok{background:var(--green-bg);color:var(--green)}
.chip.superseded{background:#eef1f6;color:var(--muted)}.chip.rejected,.chip.bad{background:var(--red-bg);color:var(--red)}.chip.sys{background:#e8eefc;color:#1e40af;text-transform:capitalize}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th{background:#f9fafb;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.6px}td,th{padding:9px 14px;text-align:left;border-bottom:1px solid var(--line)}
tr:last-child td{border-bottom:0}tr.rok td:first-child{border-left:5px solid var(--green)}tr.ralert td:first-child{border-left:5px solid var(--red)}
tr.rfail td:first-child{border-left:5px solid var(--amber)}
.pill{color:#fff;border-radius:99px;padding:1px 10px;font-size:12px;font-weight:700}.pill.green{background:var(--green)}.pill.red{background:var(--red)}.pill.amber{background:var(--amber)}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 14px}.filters a{padding:5px 14px;border-radius:99px;background:#fff;border:1px solid var(--line);color:var(--ink);font-weight:500}
.filters a.on{background:var(--navy);color:#fff;border-color:var(--navy)}.filters a:hover{text-decoration:none;border-color:#98a2b3}
.flash{border-radius:10px;padding:12px 18px;margin:0 0 16px;font-weight:500}.flash.ok{background:var(--green-bg);color:var(--green)}
.flash.err{background:var(--red-bg);color:var(--red)}
form.decide{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:12px;padding-top:12px;border-top:1px solid var(--line)}
form.decide input{padding:7px 10px;border:1px solid #cfd4dc;border-radius:8px;font:inherit}
button{font:inherit;font-weight:600;border:0;border-radius:8px;padding:8px 18px;cursor:pointer;color:#fff}
button.approve{background:var(--green)}button.reject{background:var(--red)}button:hover{filter:brightness(1.1)}
ol.steps{padding-left:22px}ol.steps li{margin:4px 0}pre{background:#f4f6f9;border:1px solid var(--line);padding:10px 12px;border-radius:8px;white-space:pre-wrap;font-size:12.5px}
.muted{color:var(--muted)}.crumbs{margin:0 0 12px}details summary{cursor:pointer;color:var(--blue);font-weight:500}
@media(max-width:760px){.kpis{grid-template-columns:repeat(2,1fr)}header.top{padding:0 12px;gap:12px}main{padding:16px 12px}}
"""

_JS = """<script>
(function(){var n=document.querySelectorAll('input[name=by]'),k='factoryReviewer',v=localStorage.getItem(k)||'';
n.forEach(function(i){if(v&&!i.value)i.value=v;});
document.querySelectorAll('form.decide').forEach(function(f){f.addEventListener('submit',function(ev){
var i=f.querySelector('input[name=by]');if(i){if(!i.value.trim()){ev.preventDefault();i.focus();i.placeholder='Enter your name first';return;}localStorage.setItem(k,i.value.trim());}
var b=ev.submitter&&ev.submitter.value;if(b&&!confirm('Mark this report as '+b.toUpperCase()+'? This is recorded and cannot be changed.'))ev.preventDefault();});});})();
</script>"""


def link(path: str, token: str = "", **params) -> str:
    """A URL that keeps the visitor's token. Empty params are left out."""
    q = {k: v for k, v in params.items() if v not in ("", None)}
    if token:
        q["token"] = token
    return path + ("?" + urlencode(q) if q else "")


def page(title: str, body: str, active: str = "", token: str = "", user: str = "", refresh_s: int = 0) -> str:
    tabs = [("dashboard", "Dashboard", link("/", token)), ("reports", "Reports", link("/reports", token)),
            ("files", "AI checks", link("/files", token))]
    nav = "".join(f'<a class="{"on" if key == active else ""}" href="{e(href)}">{label}</a>' for key, label, href in tabs)
    who = f'<div class="who">Signed in as <b>{e(user)}</b></div>' if user else ""
    refresh = f'<meta http-equiv="refresh" content="{refresh_s}">' if refresh_s else ""
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'{refresh}<title>{e(title)} - Factory Infrastructure AI</title><style>{CSS}</style>'
            f'<header class="top"><div class="brand">Factory Infrastructure <span>AI</span></div><nav>{nav}</nav>{who}</header>'
            f'<main>{body}</main>{_JS}</html>')
