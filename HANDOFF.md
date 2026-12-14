# Handoff: Factory Infrastructure AI

## About the user
- Beginner in AI. Wants simple, ELI5-style explanations with small ASCII diagrams, and short plain steps.
- Works in VS Code. Machine: macOS, Python 3.11.
- The user's earlier project, `/Users/tharunika/Desktop/my-agentic-ai`, is a different project (LangGraph investigation workflow, fake-LLM tests in `tests/fakes.py`). Do not edit it for this work.

## Goal
An AI system for a car factory's infrastructure (water, electricity, temperature, machinery, utilities, safety, monitoring). It detects abnormal conditions from sensor data, finds WHERE and WHY, and recommends next steps. An engineer approves any action.

## Key design decision
There is NO user query. Sensor data starts the flow:

    sensors -> DETECTOR (plain code: threshold / rate of change / persistence)
            -> ALERT JSON (made by code, not the LLM)
            -> ROUTER (by system: water -> Water Agent ...)
            -> AGENT (fetch live data + RAG over runbooks + LLM diagnosis)
            -> REPORT -> engineer approves

Only the diagnosis step uses an LLM. Persistence ("abnormal for 2 min") avoids false alarms from single bad readings.

## Agreed plan: build and test fully on simulated data first, then switch to real data
- M1 Fake factory simulator: DONE
- M2 Detector (threshold, rate of change, flatline, persistence; no false alarms on 24 h of normal data): DONE
- M3 Water agent (RAG runbooks + LLM diagnosis; tests use a fake LLM): NEXT
- M4 All agents + router
- M5 End-to-end tests: every catalogue scenario (103 in the spreadsheet) as a pass/fail test
- M6 Real-data readiness: data source is swappable; thresholds marked "to tune"

Test layers: (A) detector tests, plain code; (B) agent tests with a fake LLM; (C) a few end-to-end tests with the real LLM.

## What M1 built (all in /Users/tharunika/Desktop/factory-infra-ai/)
- `simulator/models.py`: SensorSpec, Reading, Fault, GroundTruth, SimulationRun
- `simulator/factory.py`: 9 sensors (water line 3: P1-P4 pressure plus flow; power feeder 2; oven zones 1-2; press 1 vibration). All normal values are EXAMPLE numbers.
- `simulator/faults.py`: fault kinds set_value, offset, drift, flatline, noise_burst
- `simulator/engine.py`: normal data (base + day/night wave + noise) plus faults. Deterministic per seed; each sensor has its own RNG, so a faulty run equals a normal run before the fault.
- `simulator/scenarios.py`: WTR-01 (water blockage between P2 and P3), PWR-01 (power spike), TMP-01 (oven overheating), MCH-08 (bearing vibration trend), MON-02 (stuck sensor). Each carries a GroundTruth (problem, location, root cause, fault start, sensors affected). Default run: 2 h, 10 s step, fault at 1 h.
- `simulator/player.py`: `replay()` yields (timestamp, [readings]) like a live feed; later a real feed should expose the same interface.
- `scripts/generate_data.py`: writes CSV and `.truth.json` into `data/generated/`
- `tests/test_simulator.py`: 16 tests, all passing
- `.venv` exists with pytest. Run: `.venv/bin/pytest -q`. Generate: `.venv/bin/python -m scripts.generate_data WTR-01 --seed 3`

Water blockage physics in WTR-01: flow goes to 0, P1 and P2 rise about 0.6 bar, P3 and P4 fall to about 0.1 bar. That pressure pattern is how an agent can later locate the blockage.

## What M2 built
- `detector/alert.py`: `Alert` (alert_id, raised_at, started_at, system, sensor_id, location, metric, unit, rule, value, limit, message; `to_dict()` for JSON)
- `detector/rules.py`: `Rule` plus `default_rules()`. Rule kinds: high, low, rate, flatline. Persistence: 120 s for thresholds, 20 s for rate, 300 s frozen for flatline. All limits are EXAMPLES ("to tune").
- `detector/detector.py`: `Detector.update(ts, readings) -> [Alert]` (streaming, remembers state per sensor and rule) and `detect(readings)` helper. One ongoing problem raises one alert per rule; it can re-alert only after the condition has been gone for `clear_s` (120 s).
- `tests/test_detector.py`: 42 tests. 24 h normal data x 5 seeds gives 0 alerts. Every scenario x 5 seeds is caught on the right sensors and never before the fault. A single bad reading and a 1-minute blip are ignored. A 5-minute fault alerts.
- Whole suite: 58 tests passing (`.venv/bin/pytest -q`).

Detection delay (seed 0, after fault start): WTR-01 and PWR-01 about 20 s (rate rule), TMP-01 about 6 min, MON-02 about 5 min, MCH-08 about 16 min.

## Status and open items
- M1 and M2 are committed (2 commits on main).
- One incident gives MANY alerts. WTR-01 raises 10 (5 sensors x a rate alert and a high/low alert). The router (M4) or the agent input must group alerts by system into one incident. Not built yet.
- PWR-01 also raises a rate alert when the spike ends (power drops back). Correct, but decide later whether "returned to normal" should be treated differently.
- Only 5 of the 103 catalogue scenarios are simulated. Add more as each agent is built, one function each in `scenarios.py`.
- `data/factory_scenario_catalogue.xlsx` exists and is committed. At M5, add a test that every simulated scenario ID exists in it.
- Thresholds and sizes are example numbers. The user planned to send the spreadsheet to maintenance, utilities, electrical and safety engineers for review.
- Undecided: LLM provider and API key (needed by M3 for the real run; tests use a fake LLM). Suggested: plain Python functions without a framework, for learning.

## Next step
Start M3: the water agent in `agents/`. Input: the water alerts grouped into one incident. Steps: fetch live data around the alert, RAG over water runbooks, LLM diagnosis (fake LLM in tests), produce a report with problem, location (use the P1-P4 pressure pattern to locate a blockage), root cause and recommended steps. Test it against the WTR-01 ground truth. Decide the LLM provider first.
