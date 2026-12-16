"""Guardrails: the AI only advises, and it must never advise bypassing a safety device.

check_steps() looks at the steps the LLM recommended:
  * a step that tells someone to bypass / disable / override / jumper a safety interlock, alarm,
    trip, relief valve or gas detector is REMOVED and a warning explains why;
  * a step that touches energy or pressure (isolate, lockout, open breaker, shut down ...) is kept but
    marked "(needs engineer approval and lock-out/tag-out)".
Plain keyword rules on purpose: easy to read, easy to audit, no AI deciding about safety.
"""
import re

SAFETY_DEVICES = r"(interlock|safety|e-?stop|emergency stop|alarm|trip|relief valve|gas detector|fire (alarm|detector|panel)|sprinkler|guard)"
_BYPASS = re.compile(rf"\b(bypass|disable|defeat|override|jumper|jump out|silence|mute|ignore|suppress|turn off|switch off|remove)\b"
                     rf".{{0,40}}\b{SAFETY_DEVICES}\b|\b{SAFETY_DEVICES}\b.{{0,40}}\b(bypass|disabled|overridden|jumpered|silenced|muted|ignored|suppressed)\b",
                     re.I)
_RISKY = re.compile(r"\b(isolate|lock ?out|tag ?out|loto|open (the )?(breaker|isolator)|de-?energi[sz]e|shut ?(down|off)|"
                    r"depressuri[sz]e|drain|vent|restart|reset (the )?(breaker|trip)|close (the )?(main )?valve)\b", re.I)
APPROVAL_NOTE = " (needs engineer approval and lock-out/tag-out)"


def check_steps(steps: list[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return (safe steps, warnings)."""
    kept, warnings = [], []
    for step in steps:
        if _BYPASS.search(step):
            warnings.append(f"Removed an unsafe step that bypasses a safety device: '{step}'")
            continue
        if _RISKY.search(step) and APPROVAL_NOTE.strip() not in step:
            step += APPROVAL_NOTE
        kept.append(step)
    if not kept:
        kept = ["Inspect the location manually and follow the site safety procedure"]
    return tuple(kept), tuple(warnings)
