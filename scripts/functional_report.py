"""Run the website tests and write a plain-English functional report: docs/functional_report.html

  python -m scripts.functional_report
Each row is one case a person could try, with PASS / FAIL and what to look at if it failed.
"""
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from html import escape as e
from pathlib import Path

from agents.ui import CSS

SUITES = ["tests/test_website_flows.py"]


def main() -> int:
    xml = Path("data/functional.xml")
    xml.parent.mkdir(exist_ok=True)
    cmd = [sys.executable, "-m", "pytest", "-q", "-n", "4", f"--junitxml={xml}", *SUITES]
    code = subprocess.run(cmd, capture_output=True, text=True).returncode
    cases = []
    for tc in ET.parse(xml).getroot().iter("testcase"):
        doc = tc.get("name")
        func = tc.get("name").split("[")[0]
        text = _docstring(func) or doc
        group, _, case = text.partition(" :: ")
        outcome = "FAIL" if tc.find("failure") is not None or tc.find("error") is not None else \
            "SKIP" if tc.find("skipped") is not None else "PASS"
        detail = ""
        if outcome == "FAIL":
            f = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
            detail = (f.get("message") or "")[:300]
        variant = tc.get("name")[len(func):]
        cases.append((group if case else "Other", (case or group) + (f" {variant}" if variant else ""), outcome, detail))
    groups: dict[str, list] = {}
    for g, c, o, d in cases:
        groups.setdefault(g, []).append((c, o, d))
    passed = sum(o == "PASS" for _, _, o, _ in cases)
    failed = sum(o == "FAIL" for _, _, o, _ in cases)
    skipped = len(cases) - passed - failed
    banner = "green" if not failed else "red"
    body = "".join(
        f'<h2>{e(g)} ({sum(o == "PASS" for _, o, _ in rows)}/{len(rows)})</h2><table><tr><th style="width:70%">Case</th><th>Result</th></tr>'
        + "".join(f'<tr class="{"rok" if o == "PASS" else "ralert"}"><td>{e(c)}{f"<br><small class=muted>{e(d)}</small>" if d else ""}</td>'
                  f'<td><span class="pill {"green" if o == "PASS" else "red" if o == "FAIL" else "amber"}">{o}</span></td></tr>' for c, o, d in rows)
        + "</table>" for g, rows in groups.items())
    html = (f'<!doctype html><meta charset=utf-8><title>Functional report</title><style>{CSS}</style><main>'
            f'<h1>Website functional report</h1><p class="sub">Run {datetime.now():%Y-%m-%d %H:%M}. Every case is a real request to a running copy of the website.</p>'
            f'<div class="banner {banner}"><div class="icon">{"&#10004;" if not failed else "&#9888;"}</div><div>'
            f'<div class="t">{passed} of {len(cases)} cases passed</div><div class="s">{failed} failed, {skipped} skipped</div></div></div>{body}'
            '<h2>Not covered by these tests</h2><p class="muted">Clicking in a real browser (the "Are you sure?" pop-up and remembering your name '
            'are small JavaScript that these tests only check for, they do not run it); real Slack/e-mail delivery; hosting on a public address.</p></main>')
    out = Path("docs/functional_report.html")
    out.write_text(html)
    print(f"{passed} passed, {failed} failed, {skipped} skipped -> {out}")
    return 1 if failed else 0


def _docstring(func: str) -> str:
    import ast
    tree = ast.parse(Path(SUITES[0]).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func:
            return (ast.get_docstring(node) or "").splitlines()[0] if ast.get_docstring(node) else ""
    return ""


if __name__ == "__main__":
    sys.exit(main())
