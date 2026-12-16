"""Writes EXAMPLE runbooks (one .md per plant scenario) from the table in simulator/plant.py.

  python -m scripts.build_runbooks

It never overwrites a runbook that already exists, so engineers can edit the files by hand.
Title = the catalogue scenario name. The 'Symptoms' line uses the location, the measured
quantity and how the signal behaves, because that is what the agent searches with.
"""
from pathlib import Path

from simulator.catalogue import load_catalogue
from simulator.plant import SPECS, spec_system

ROOT = Path(__file__).resolve().parents[1] / "agents" / "runbooks"
FOLDER = {"water": "water", "electricity": "electricity", "temperature": "temperature",
          "machinery": "machinery", "monitoring": "monitoring", "utilities": "utilities",
          "safety": "safety", "effluent": "effluent"}


def symptoms(s) -> str:
    kind = s.fault[0]
    if kind == "drop":
        return f"{s.loc} {s.metric}: no data, offline, silent, missing signal, readings stopped"
    if kind == "set":
        high = s.fault[1] > s.base
    else:
        high = s.fault[1] > 0
    direction = "high above" if high else "low below"
    if s.rules and s.rules[0][0] == "diff":
        direction = "high above low below differs from its twin sensor"
    if kind == "drift":
        shape = f"gradual drift trend slowly {'rising' if high else 'falling'} worsening"
    else:
        shape = "sudden jump spike"
    return f"{s.loc} {s.metric} {direction}, {shape}, persistent still abnormal"


def main() -> None:
    names = {c.id: c.name for c in load_catalogue()}
    written = 0
    for s in SPECS:
        folder = ROOT / FOLDER[spec_system(s.id)]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (s.id.lower().replace("-", "_") + ".md")
        if path.exists():
            continue
        steps = "\n".join(f"{i}. {t}." for i, t in enumerate(s.steps.split("|"), 1))
        path.write_text(f"# {names[s.id]}\nSymptoms: {symptoms(s)}.\nLikely causes: {s.causes}.\nSteps:\n{steps}\n")
        written += 1
    print(f"wrote {written} runbooks (existing files untouched)")


if __name__ == "__main__":
    main()
