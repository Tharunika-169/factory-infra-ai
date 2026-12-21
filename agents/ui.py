"""Shared look for every web page: sidebar, top bar, colours, small drawing helpers.
Plain HTML + CSS + a little JavaScript. No external files, so it works offline."""
from datetime import datetime, timezone
from html import escape as e
from urllib.parse import urlencode

ICONS = {"water": "&#128167;", "electricity": "&#9889;", "temperature": "&#127777;", "machinery": "&#9881;",
         "utilities": "&#128168;", "safety": "&#129519;", "effluent": "&#129514;", "quality": "&#10004;",
         "monitoring": "&#128225;", "cross-system": "&#128279;"}

CSS = """
:root{--navy:#0b1220;--navy2:#141e33;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;--bg:#f1f5f9;--card:#fff;
--green:#16a34a;--green-d:#15803d;--green-bg:#dcfce7;--red:#b4412f;--red-d:#8f2f22;--red-bg:#fbeae6;--amber:#d97706;--amber-bg:#fef3c7;
--blue:#2563eb;--blue-bg:#dbeafe;--shadow:0 1px 2px rgba(15,23,42,.06),0 1px 3px rgba(15,23,42,.08);--shadow2:0 10px 25px -8px rgba(15,23,42,.25)}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;font:14px/1.55 Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg);-webkit-font-smoothing:antialiased}
a{color:var(--blue);text-decoration:none}a:hover{text-decoration:underline}
.app{display:flex;min-height:100vh}
aside.side{width:236px;background:linear-gradient(180deg,var(--navy),var(--navy2));color:#cbd5e1;position:fixed;inset:0 auto 0 0;display:flex;flex-direction:column;padding:20px 14px;z-index:10}
.logo{display:flex;align-items:center;gap:10px;color:#fff;font-weight:700;font-size:15px;padding:4px 8px 22px}
.logo i{font-style:normal;display:grid;place-items:center;width:34px;height:34px;border-radius:10px;background:linear-gradient(135deg,#22c55e,#0ea5e9);font-size:18px}
.logo small{display:block;font-weight:500;color:#94a3b8;font-size:11px;letter-spacing:.4px}
aside nav{display:flex;flex-direction:column;gap:2px}
aside nav a{display:flex;align-items:center;gap:12px;color:#cbd5e1;padding:10px 12px;border-radius:9px;font-weight:500}
aside nav a i{font-style:normal;width:20px;text-align:center;opacity:.9}
aside nav a:hover{background:#ffffff12;color:#fff;text-decoration:none}
aside nav a.on{background:#ffffff1f;color:#fff;box-shadow:inset 3px 0 0 #22c55e}
aside .foot{margin-top:auto;font-size:12px;color:#94a3b8;padding:12px 10px;border-top:1px solid #ffffff18}
aside .foot b{color:#e2e8f0}
.content{margin-left:236px;flex:1;min-width:0}
.topbar{height:60px;background:#fffc;backdrop-filter:blur(8px);border-bottom:1px solid var(--line);display:flex;align-items:center;gap:16px;padding:0 32px;position:sticky;top:0;z-index:5}
.topbar h1{font-size:17px;margin:0;font-weight:650}.topbar .sp{flex:1}
.live{display:inline-flex;align-items:center;gap:8px;border-radius:99px;padding:5px 14px;font-weight:600;font-size:13px}
.live::before{content:"";width:9px;height:9px;border-radius:50%;background:currentColor;box-shadow:0 0 0 0 currentColor;animation:pulse 2s infinite}
.live.green{background:var(--green-bg);color:var(--green-d)}.live.red{background:var(--red-bg);color:var(--red-d)}.live.amber{background:var(--amber-bg);color:var(--amber)}
@keyframes pulse{0%{box-shadow:0 0 0 0 #16a34a66}70%{box-shadow:0 0 0 8px #16a34a00}100%{box-shadow:0 0 0 0 #16a34a00}}
.live.red::before{animation-name:pulsered}@keyframes pulsered{0%{box-shadow:0 0 0 0 #b4412f66}70%{box-shadow:0 0 0 8px #b4412f00}100%{box-shadow:0 0 0 0 #b4412f00}}
.who{color:var(--muted);font-size:13px}
main{padding:26px 32px 56px;max-width:1280px}
h2{font-size:12px;text-transform:uppercase;letter-spacing:1px;color:var(--muted);margin:32px 0 12px;font-weight:700}
h3{margin:0}.sub{color:var(--muted);margin:2px 0 20px}.muted{color:var(--muted)}
.hero{display:flex;align-items:center;gap:30px;border-radius:18px;padding:26px 34px;color:#fff;box-shadow:var(--shadow2);position:relative;overflow:hidden}
.hero::after{content:"";position:absolute;right:-60px;top:-80px;width:300px;height:300px;border-radius:50%;background:#ffffff14}
.hero.green{background:linear-gradient(135deg,#16a34a,#0f766e)}.hero.red{background:linear-gradient(135deg,#a9402f,#6b2a22)}.hero.amber{background:linear-gradient(135deg,#f59e0b,#b45309)}
.hero .t{font-size:30px;font-weight:750;letter-spacing:-.3px;line-height:1.15}.hero .s{opacity:.93;font-size:15px;margin-top:6px;max-width:620px}
.hero .ring{flex:none;position:relative;width:118px;height:118px}.hero .ring b{position:absolute;inset:0;display:grid;place-items:center;font-size:30px;font-weight:750}
.hero .ring small{position:absolute;left:0;right:0;bottom:24px;text-align:center;font-size:11px;opacity:.85}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin:18px 0}
.kpi{background:var(--card);border-radius:14px;padding:16px 20px;box-shadow:var(--shadow);border-top:4px solid var(--line)}
.kpi b{display:block;font-size:30px;line-height:1.15;letter-spacing:-.5px}.kpi span{color:var(--muted);font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.7px}
.kpi.red{border-top-color:var(--red)}.kpi.red b{color:var(--red)}.kpi.green{border-top-color:var(--green)}.kpi.green b{color:var(--green)}.kpi.blue{border-top-color:var(--blue)}.kpi.amber{border-top-color:var(--amber)}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(212px,1fr));gap:14px}
a.tile{display:flex;gap:14px;align-items:center;background:var(--card);border-radius:14px;padding:16px 18px;color:var(--ink);box-shadow:var(--shadow);border:1px solid transparent;border-left:6px solid var(--green);transition:transform .12s,box-shadow .12s}
a.tile:hover{transform:translateY(-3px);box-shadow:var(--shadow2);text-decoration:none}
a.tile .ic{font-size:26px;width:46px;height:46px;border-radius:12px;display:grid;place-items:center;background:var(--green-bg);flex:none}
a.tile b{display:block;text-transform:capitalize;font-size:15px}a.tile small{color:var(--green-d);font-weight:600}
a.tile.red{border-left-color:var(--red);background:linear-gradient(90deg,#fdf4f2,#fff)}a.tile.red .ic{background:var(--red-bg)}a.tile.red small{color:var(--red-d)}
a.tile .dot{margin-left:auto;width:12px;height:12px;border-radius:50%;background:var(--green)}a.tile.red .dot{background:var(--red);animation:blink 2.4s infinite}
@keyframes blink{50%{opacity:.35}}
.grid2{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:22px}
.card{background:var(--card);border-radius:14px;padding:18px 22px;margin:0 0 16px;box-shadow:var(--shadow)}
.card h3{font-size:15px;margin-bottom:10px}
a.alert{display:block;color:inherit;background:var(--card);border-radius:12px;padding:14px 18px 14px 22px;margin:0 0 12px;box-shadow:var(--shadow);position:relative;overflow:hidden}
a.alert::before{content:"";position:absolute;left:0;top:0;bottom:0;width:6px;background:var(--red)}
a.alert:hover{box-shadow:var(--shadow2);text-decoration:none;transform:translateY(-1px)}a.alert h3{font-size:16px;margin:6px 0 4px}
a.alert .go{float:right;color:#fff;background:var(--blue);padding:4px 14px;border-radius:8px;font-weight:600;font-size:13px}
.chip{display:inline-block;border-radius:99px;padding:2px 11px;font-size:12px;font-weight:650;margin-right:6px;background:#eef2f7;color:#334155}
.chip.pending{background:var(--amber-bg);color:#92400e}.chip.approved,.chip.ok{background:var(--green-bg);color:var(--green-d)}
.chip.rejected,.chip.bad{background:var(--red-bg);color:var(--red-d)}.chip.sys{background:var(--blue-bg);color:#1e40af;text-transform:capitalize}.chip.superseded{background:#eef2f7;color:var(--muted)}
.feed{list-style:none;margin:0;padding:0}.feed li{display:flex;gap:12px;padding:10px 0;border-bottom:1px solid var(--line)}.feed li:last-child{border:0}
.feed .dot{flex:none;width:30px;height:30px;border-radius:50%;display:grid;place-items:center;font-size:14px;background:#eef2f7}
.feed .dot.approved{background:var(--green-bg)}.feed .dot.rejected{background:var(--red-bg)}.feed .dot.pending{background:var(--amber-bg)}
.feed small{color:var(--muted);display:block}
table{border-collapse:collapse;width:100%;background:var(--card);border-radius:14px;overflow:hidden;box-shadow:var(--shadow)}
th{background:#f8fafc;color:var(--muted);font-size:11.5px;text-transform:uppercase;letter-spacing:.7px;font-weight:700}
td,th{padding:11px 16px;text-align:left;border-bottom:1px solid var(--line)}tr:last-child td{border-bottom:0}
table.rows tr.row{cursor:pointer}table.rows tr.row:hover td{background:#f8fafc}
tr.rok td:first-child{border-left:5px solid var(--green)}tr.ralert td:first-child{border-left:5px solid var(--red)}tr.rfail td:first-child{border-left:5px solid var(--amber)}
.pill{color:#fff;border-radius:99px;padding:2px 11px;font-size:12px;font-weight:700}.pill.green{background:var(--green)}.pill.red{background:var(--red)}.pill.amber{background:var(--amber)}
.toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:14px}
.seg{display:inline-flex;background:#e2e8f0;border-radius:10px;padding:3px}.seg a{padding:6px 14px;border-radius:8px;color:#334155;font-weight:600}
.seg a.on{background:#fff;box-shadow:var(--shadow);color:var(--ink)}.seg a:hover{text-decoration:none}
.sel{display:flex;flex-wrap:wrap;gap:6px}.sel a{padding:4px 12px;border-radius:99px;background:#fff;border:1px solid var(--line);color:#334155;font-weight:500;text-transform:capitalize}
.sel a.on{background:var(--navy);color:#fff;border-color:var(--navy)}.sel a:hover{text-decoration:none;border-color:#94a3b8}
input.search{padding:8px 14px;border:1px solid #cbd5e1;border-radius:10px;font:inherit;min-width:240px;margin-left:auto}
.flash{border-radius:12px;padding:13px 18px;margin:0 0 18px;font-weight:550}.flash.ok{background:var(--green-bg);color:var(--green-d)}.flash.err{background:var(--red-bg);color:var(--red-d)}
.crumbs{margin:0 0 14px;color:var(--muted)}
.detail{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(300px,1fr);gap:24px;align-items:start}
.side-sticky{position:sticky;top:78px}
.stepper{display:flex;margin:14px 0 22px;background:var(--card);border-radius:14px;padding:16px 10px;box-shadow:var(--shadow)}
.stepper .st{flex:1;text-align:center;position:relative;color:var(--muted);font-size:12.5px}
.stepper .st::before{content:"";position:absolute;top:15px;left:-50%;width:100%;height:3px;background:var(--line)}.stepper .st:first-child::before{display:none}
.stepper .st.done::before,.stepper .st.cur::before{background:var(--green)}
.stepper .n{position:relative;width:32px;height:32px;margin:0 auto 6px;border-radius:50%;display:grid;place-items:center;font-weight:700;background:var(--line);color:#64748b;z-index:1}
.stepper .done .n{background:var(--green);color:#fff}.stepper .cur .n{background:var(--amber);color:#fff;box-shadow:0 0 0 5px var(--amber-bg)}
.stepper .rej .n{background:var(--red);color:#fff}.stepper b{display:block;color:var(--ink)}
.kv{display:grid;grid-template-columns:120px 1fr;gap:6px 14px}.kv dt{color:var(--muted);font-weight:600}.kv dd{margin:0}
ol.steps{list-style:none;padding:0;margin:8px 0 0;counter-reset:s}ol.steps li{counter-increment:s;display:flex;gap:12px;padding:10px 12px;border-radius:10px;margin:6px 0;background:#f8fafc;border:1px solid var(--line)}
ol.steps li::before{content:counter(s);flex:none;width:26px;height:26px;border-radius:50%;background:var(--blue);color:#fff;font-weight:700;display:grid;place-items:center;font-size:13px}
ol.steps label{cursor:pointer;flex:1}ol.steps input:checked+span{text-decoration:line-through;color:var(--muted)}
pre{background:#0f172a;color:#e2e8f0;padding:14px 16px;border-radius:10px;white-space:pre-wrap;font-size:12.5px;margin:8px 0}
.decide-card{border-top:5px solid var(--amber)}.decide-card.approved{border-top-color:var(--green)}.decide-card.rejected{border-top-color:var(--red)}
.decide-card textarea,.decide-card input{width:100%;padding:9px 12px;border:1px solid #cbd5e1;border-radius:10px;font:inherit;margin:4px 0 10px}
.decide-card label{font-weight:600;font-size:13px}
.btns{display:flex;gap:10px}.btns button{flex:1;font:inherit;font-weight:700;border:0;border-radius:10px;padding:12px;cursor:pointer;color:#fff;font-size:15px}
button.approve{background:var(--green)}button.reject{background:var(--red)}.btns button:hover{filter:brightness(1.08)}
.next{background:#f8fafc;border:1px dashed #cbd5e1;border-radius:12px;padding:12px 16px;margin-top:14px;font-size:13px}
.next h4{margin:0 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.8px;color:var(--muted)}.next ul{margin:0;padding-left:18px}
.timeline{list-style:none;margin:0;padding:0 0 0 6px;border-left:3px solid var(--line)}.timeline li{position:relative;padding:0 0 14px 18px}
.timeline li::before{content:"";position:absolute;left:-10px;top:4px;width:13px;height:13px;border-radius:50%;background:var(--blue);border:3px solid #fff;box-shadow:0 0 0 2px var(--blue)}
.timeline small{color:var(--muted);display:block}
details summary{cursor:pointer;color:var(--blue);font-weight:600}
.chart{display:flex;align-items:flex-end;gap:5px;height:90px;padding:6px 0}.chart i{flex:1;min-width:6px;border-radius:4px 4px 0 0;background:var(--green);opacity:.85}
.chart i.r{background:var(--red)}.chart i.a{background:var(--amber)}
@media(max-width:1000px){.kpis{grid-template-columns:repeat(2,1fr)}.grid2,.detail{grid-template-columns:1fr}.side-sticky{position:static}}
@media(max-width:760px){aside.side{position:static;width:auto;flex-direction:row;flex-wrap:wrap;padding:8px}.app{display:block}.content{margin-left:0}.logo{padding:4px}aside .foot{display:none}main{padding:16px}.topbar{padding:0 16px}}
"""

_JS = """<script>
(function(){var k='factoryReviewer',v=localStorage.getItem(k)||'';
document.querySelectorAll('input[name=by]').forEach(function(i){if(v&&!i.value)i.value=v;});
document.querySelectorAll('form.decide').forEach(function(f){f.addEventListener('submit',function(ev){
var i=f.querySelector('input[name=by]');if(i){if(!i.value.trim()){ev.preventDefault();i.focus();i.placeholder='Enter your name first';return;}localStorage.setItem(k,i.value.trim());}
var b=ev.submitter&&ev.submitter.value;if(b&&!confirm('Mark this report as '+b.toUpperCase()+'?\\nIt is recorded with your name and cannot be changed.'))ev.preventDefault();});});
var s=document.getElementById('q');if(s)s.addEventListener('input',function(){var t=s.value.toLowerCase();document.querySelectorAll('tr.row').forEach(function(r){r.style.display=r.textContent.toLowerCase().indexOf(t)<0?'none':'';});});
document.querySelectorAll('tr.row[data-href]').forEach(function(r){r.addEventListener('click',function(ev){if(ev.target.tagName!=='A')location=r.dataset.href;});});
})();
</script>"""


def link(path: str, token: str = "", **params) -> str:
    """A URL that keeps the visitor's token. Empty params are left out."""
    q = {k: v for k, v in params.items() if v not in ("", None)}
    if token:
        q["token"] = token
    return path + ("?" + urlencode(q) if q else "")


def when(iso: str | None, short: bool = False) -> str:
    """'5 min ago' for real clocks; the written date for simulated data (it has no time zone)."""
    if not iso:
        return "running..."
    t = datetime.fromisoformat(iso)
    if t.tzinfo is None:
        return t.strftime("%b %d, %H:%M") + ("" if short else " (data time)")
    s = (datetime.now(timezone.utc) - t).total_seconds()
    return "just now" if s < 10 else f"{int(s)} s ago" if s < 120 else f"{int(s // 60)} min ago" if s < 7200 \
        else f"{int(s // 3600)} h ago" if s < 172800 else t.strftime("%b %d, %H:%M")


def ring(ok: int, total: int, colour: str = "#fff") -> str:
    """A small donut: how many systems are fine."""
    frac = ok / total if total else 1
    c = 2 * 3.14159 * 48
    return (f'<svg viewBox="0 0 120 120" width="118" height="118"><circle cx="60" cy="60" r="48" fill="none" stroke="#ffffff40" stroke-width="12"/>'
            f'<circle cx="60" cy="60" r="48" fill="none" stroke="{colour}" stroke-width="12" stroke-linecap="round" '
            f'stroke-dasharray="{c * frac:.1f} {c:.1f}" transform="rotate(-90 60 60)"/></svg>')


def page(title: str, body: str, active: str = "", token: str = "", user: str = "", refresh_s: int = 0,
         status: tuple[str, str] = ("green", "All systems normal"), subtitle: str = "") -> str:
    items = [("dashboard", "&#9632;", "Dashboard", link("/", token)), ("reports", "&#9776;", "Reports", link("/reports", token)),
             ("activity", "&#9201;", "Activity", link("/activity", token)), ("files", "&#10003;", "AI checks", link("/files", token))]
    nav = "".join(f'<a class="{"on" if key == active else ""}" href="{e(href)}"><i>{icon}</i><span>{label}</span></a>'
                  for key, icon, label, href in items)
    who = f'<span class="who">Signed in as <b>{e(user)}</b></span>' if user else ""
    refresh = f'<meta http-equiv="refresh" content="{refresh_s}">' if refresh_s else ""
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'{refresh}<title>{e(title)} - Factory Infrastructure AI</title><style>{CSS}</style>'
            f'<div class="app"><aside class="side"><div class="logo"><i>&#127981;</i><div>Factory AI<small>INFRASTRUCTURE MONITOR</small></div></div>'
            f'<nav>{nav}</nav><div class="foot">The AI only <b>recommends</b>.<br>Nothing happens to the plant until an engineer decides.</div></aside>'
            f'<div class="content"><div class="topbar"><h1>{e(title)}</h1><span class="muted">{e(subtitle)}</span><span class="sp"></span>'
            f'<span class="live {status[0]}">{e(status[1])}</span>{who}</div><main>{body}</main></div></div>{_JS}</html>')


def login_page(error: str = "", locked: bool = False) -> str:
    """The sign-in screen of the public website (standalone: no menu, nothing to click before signing in)."""
    msg = f'<div class="flash err" style="margin:0 0 14px">{e(error)}</div>' if error else ""
    form = ("" if locked else
            '<form method="post" action="/login"><label for="key" style="display:block;font-weight:600;margin-bottom:6px">Access key</label>'
            '<input id="key" name="key" type="password" autocomplete="current-password" autofocus required '
            'style="width:100%;padding:11px;border:1px solid #d9d4cf;border-radius:8px;font-size:15px;box-sizing:border-box">'
            '<button type="submit" style="margin-top:14px;width:100%;padding:11px;border:0;border-radius:8px;background:#b4412f;'
            'color:#fff;font-size:15px;font-weight:600;cursor:pointer">Sign in</button></form>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Sign in - Factory Infrastructure AI</title><body style="margin:0;min-height:100vh;display:grid;place-items:center;'
            'background:#f6f3f0;font-family:system-ui,sans-serif;color:#2b2320"><div style="width:min(380px,92vw);background:#fff;'
            'padding:30px;border-radius:14px;box-shadow:0 8px 30px #0001"><div style="font-size:34px">&#127981;</div>'
            '<h1 style="margin:6px 0 2px;font-size:22px">Factory AI</h1><p style="margin:0 0 20px;color:#7a6f69;font-size:13px">'
            'INFRASTRUCTURE MONITOR</p>' + msg + form +
            '<p style="margin:18px 0 0;font-size:12px;color:#7a6f69">The AI only recommends. An engineer decides.</p></div></body></html>')
