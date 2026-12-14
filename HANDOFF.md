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
- M3 Water agent (RAG runbooks + LLM diagnosis; tests use a fake LLM): DONE
- M4 All agents + router: DONE
- M5 End-to-end tests: every catalogue scenario (103 in the spreadsheet) as a pass/fail test: NEXT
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

## What M3 built
- `agents/incident.py`: `Incident` and `group_alerts()` (same system + alerts within 10 min = one incident). First version of the router's grouping; M4 extends it.
- `agents/data_source.py`: `DataSource` interface (`window(sensor_id, start, end) -> values`) and `ListDataSource` for simulated readings. A real historian class replaces it at M6.
- `agents/llm.py`: `LLM` interface (`complete(prompt) -> str`) and `FakeLLM` (string, list or function reply; keeps `.prompts`). No real provider class yet.
- `agents/rag.py`: `RunbookStore` with plain word-match retrieval over `.md` files (no embeddings; same `retrieve()` interface can be swapped later).
- `agents/water_config.py`: water line layout (P1-P4 in flow order, flow sensor) and example limits (RISE 0.2 bar, COLLAPSE -1.0 bar). A test keeps it in sync with the simulator.
- `agents/water_agent.py`: `WaterAgent(llm, source, runbooks).investigate(incident) -> Report`. Steps: fetch before/now pressure and flow, locate by code (`locate()`: blockage | drop_between | supply_side | no_collapse | unknown), RAG, LLM JSON diagnosis (retry once on bad JSON; falls back to a code-only report with `llm_ok=False`).
- `agents/report.py`: `Report` (problem, location, root_cause, recommended_steps, evidence, runbooks_used, llm_ok, needs_approval=True).
- `agents/runbooks/water/`: 3 EXAMPLE runbooks (blockage/closed valve, pump/supply failure, pipe leak). Need review by real water engineers.
- `tests/fakes.py` (`diagnose_from_prompt`: fake LLM that answers only from the prompt) and `tests/test_water_agent.py` (20 tests). Whole suite: 78 passing.

Design choice: WHERE is computed by plain code (exact, testable); the LLM explains why and what next from the facts and runbooks. The fake-LLM tests check the plumbing (right facts and runbook reach the prompt, no answer key leaks, output parsed), NOT real LLM quality. That is test layer C, still to do.

## What M4 built
- `agents/base.py`: `BaseAgent` + `Analysis(evidence, location, rag_query)`. Shared steps: RAG, prompt (adds a `Location:` line), LLM call with one retry, code-only fallback report. A new agent only implements `analyze(incident)`.
- `agents/water_agent.py`: refactored onto `BaseAgent` (only the water-specific locator and facts remain; its tests were unchanged).
- `agents/sensor_agent.py`: `SensorAgent(system, role, ...)`, a generic agent for electricity, temperature, machinery, monitoring. Per alerting sensor it computes typical value (median of the hour ending 5 min before the problem), peak, latest, recovered or not, and SHAPE (sudden = a rate alert, gradual, frozen). These become facts and search words.
- `agents/router.py`: `Router(agents).handle(alerts) -> [Report]` and `build_router(llm, source)`. Groups alerts into incidents, dispatches by system. Missing agent or crashing agent gives a flagged Report (`llm_ok=False`) and the other incidents continue.
- `agents/incident.py`: `routing_system(alert)`: a `flatline` alert routes to "monitoring" whatever the sensor measures. Incident gap raised from 10 to 30 min (so the PWR-01 spike and its end-of-spike rate alert are one incident). Example value, to tune.
- `agents/runbooks/{electricity,temperature,machinery,monitoring}/`: 2 EXAMPLE runbooks each (8 new), written so the "Likely causes" line is realistic. Need review by real engineers.
- `tests/fakes.py`: added `diagnose_generic` (fake LLM that answers only from the prompt). `tests/test_router.py`: 22 tests (40 with parametrization). Whole suite: 118 passing.

Full chain now works on the simulator: sensors -> detector -> router -> agent -> Report, one correct report per scenario for 5 seeds each, none on a normal day.

## Status and open items
- M1 to M4 are committed on main.
- Undecided: LLM provider and API key. Needed for a real run and for layer C tests (real LLM, a few scenarios). Write one class with `complete(prompt)`.
- Only 5 of the 103 catalogue scenarios are simulated (WTR-01, PWR-01, TMP-01, MCH-08, MON-02), one per agent. Only the water agent has a real locator; the SensorAgent reports facts and lets the LLM reason.
- Not built yet: utilities and safety agents (no sensors or scenarios for them in the simulator).
- RAG returns the top 2 runbooks even if the 2nd is only loosely related. A relevance cutoff is a possible tuning step.
- Fake-LLM tests check the plumbing (right facts and runbook reach the prompt, no answer key leaks, output parsed), NOT real LLM quality.
- `data/factory_scenario_catalogue.xlsx` exists. At M5, add a test that every simulated scenario ID exists in it.
- Thresholds, runbooks, gaps and sizes are example values. The user planned to send the spreadsheet to maintenance, utilities, electrical and safety engineers for review.
- `docs/project-overview.html` explains the project for newcomers; keep its roadmap statuses current.

## Next step
Start M5: end-to-end tests over the scenario catalogue. First read `data/factory_scenario_catalogue.xlsx` (columns, the 103 IDs, which systems). Then: (1) a test that every simulated scenario ID exists in the catalogue; (2) a table-driven end-to-end test (scenario -> detect -> router -> report) so adding a scenario is one `scenarios.py` function plus one table row; (3) a coverage report of catalogue scenarios simulated vs not, per system; (4) add more scenarios, prioritising the ones that exercise different detector rules and agent patterns (low values, noise bursts, multi-sensor, utilities and safety). Decide whether utilities and safety get agents or are folded into existing ones.
