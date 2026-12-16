"""Detector rules in a JSON file, so engineers can review and tune limits WITHOUT touching code.

  python -m scripts.export_rules            # writes config/rules.json from the built-in examples
  (engineers edit limits / persistence / severity)
  python -m scripts.monitor --rules config/rules.json ...

Every rule is checked when loaded, so a typo is caught at start-up, not at 3 a.m.
"""
import json
from dataclasses import asdict
from pathlib import Path

from detector.rules import Rule

KINDS = {"high", "low", "rate", "rise", "fall", "flatline", "nodata", "diff", "band"}
SEVERITIES = {"critical", "high", "medium", "low"}


def rules_to_json(rules: list[Rule]) -> list[dict]:
    return [{k: v for k, v in asdict(r).items() if v not in (None, "", ())} for r in rules]


def validate(entry: dict) -> Rule:
    sensor, kind = entry.get("sensor_id"), entry.get("kind")
    if not sensor:
        raise ValueError(f"rule without sensor_id: {entry}")
    if kind not in KINDS:
        raise ValueError(f"{sensor}: unknown kind {kind!r} (allowed: {sorted(KINDS)})")
    if entry.get("severity", "high") not in SEVERITIES:
        raise ValueError(f"{sensor}: unknown severity {entry['severity']!r}")
    if kind in ("high", "low", "rate", "rise", "fall", "diff") and not isinstance(entry.get("limit"), (int, float)):
        raise ValueError(f"{sensor}: a {kind} rule needs a numeric limit")
    if kind in ("rate", "rise", "fall", "flatline", "nodata") and not entry.get("window_s", 0) > 0:
        raise ValueError(f"{sensor}: a {kind} rule needs window_s > 0")
    if kind == "diff" and not entry.get("other"):
        raise ValueError(f"{sensor}: a diff rule needs 'other' (the twin sensor)")
    for key in ("persist_s", "clear_s", "window_s"):
        if entry.get(key, 0) < 0:
            raise ValueError(f"{sensor}: {key} cannot be negative")
    if kind == "band":
        bands = entry.get("bands") or []
        if len(bands) not in (24, 168) or any(len(b) != 2 or b[0] > b[1] for b in bands):
            raise ValueError(f"{sensor}: a band rule needs 24 (daily) or 168 (weekly) [low, high] pairs")
    if entry.get("gate") and not any(op in entry["gate"] for op in "<>"):
        raise ValueError(f"{sensor}: gate must look like 'SENSOR>0.5' or 'SENSOR<0.5'")
    allowed = set(Rule.__dataclass_fields__)
    extra = set(entry) - allowed - {"sensor_id"}
    if extra:
        raise ValueError(f"{sensor}: unknown fields {sorted(extra)}")
    fields = dict(entry)
    if "bands" in fields:
        fields["bands"] = tuple((float(lo), float(hi)) for lo, hi in fields["bands"])
    return Rule(**fields)


def rules_from_json(data: list[dict]) -> list[Rule]:
    return [validate(e) for e in data]


def save_rules(rules: list[Rule], path: str | Path) -> None:
    Path(path).write_text(json.dumps(rules_to_json(rules), indent=1) + "\n")


def load_rules(path: str | Path) -> list[Rule]:
    return rules_from_json(json.loads(Path(path).read_text()))
