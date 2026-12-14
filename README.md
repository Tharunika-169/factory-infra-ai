# Factory Infrastructure AI

Detects abnormal conditions in a (simulated) car factory's infrastructure, finds where and why,
and recommends next steps. Built on simulated data first; real data comes after end-to-end tests pass.

## Flow

    simulator -> detector -> router -> agents (live data + RAG + LLM) -> report

## Milestones

- [x] M1  Fake factory simulator
- [ ] M2  Detector (threshold, rate of change, persistence)
- [ ] M3  Water agent (RAG runbooks + LLM diagnosis)
- [ ] M4  All agents + router
- [ ] M5  End-to-end tests for every catalogue scenario
- [ ] M6  Real-data readiness

## M1: simulator

    simulator/models.py     data containers (SensorSpec, Reading, Fault, GroundTruth)
    simulator/factory.py    which sensors exist and their normal values (EXAMPLE numbers)
    simulator/faults.py     fault kinds: set_value, offset, drift, flatline, noise_burst
    simulator/engine.py     normal data + injected faults (deterministic per seed)
    simulator/scenarios.py  scenarios keyed by catalogue ID: WTR-01 PWR-01 TMP-01 MCH-08 MON-02
    simulator/player.py     replay readings like a live feed
    scripts/generate_data.py  write CSV + correct-answer JSON

## Run

    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
    .venv/bin/pytest -q
    .venv/bin/python -m scripts.generate_data WTR-01 --seed 3     # -> data/generated/

`data/factory_scenario_catalogue.xlsx` is the draft scenario list (103 scenarios, thresholds are examples).
