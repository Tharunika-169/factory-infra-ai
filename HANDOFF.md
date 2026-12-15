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
- M5 End-to-end tests over the catalogue (one test per catalogue ID; 12 simulated and passing, 91 skipped with a reason): DONE for the framework, coverage 12/103
- M5+ Live operation (dispatcher, parallel runner, grouping, cross-system, report store and approval page, real LLM connectors): DONE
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

## What M5 built
- `simulator/catalogue.py`: reads `data/factory_scenario_catalogue.xlsx` with the standard library only (no openpyxl). `load_catalogue()`, `summary_totals()`, `PREFIX_SYSTEM`, `SYSTEM_AGENT`, and `pending_reason()` (a keyword HEURISTIC guess of why a scenario is not simulated).
- `tests/test_catalogue.py`: catalogue has 103 unique IDs and matches its own Summary sheet; every simulated scenario exists in the catalogue and agrees on name, system and agent; ONE TEST PER CATALOGUE ID (103): simulated ones run the full chain on 3 seeds (sensors -> detector -> router -> agent -> Report: one report, right system, right location, right runbook first, expected root-cause word), unsimulated ones are skipped with the reason (`pytest -rs` lists them).
- `tests/expectations.py`: `EXPECTED` table (scenario -> first runbook, root-cause word). To add a scenario: one function in `simulator/scenarios.py` + one row here.
- `scripts/catalogue_coverage.py`: `python -m scripts.catalogue_coverage` prints progress per system, the reasons for pending ones, and the critical scenarios still missing.
- 5 new scenarios (now 10 simulated): WTR-03 low pressure (supply_side pattern), WTR-05 pipe leak (drop_between), TMP-02 oven too cold (a falling value), MCH-01 high vibration (sudden), PWR-02 overload (sustained). Each exercises a different locator pattern or runbook choice.
- Detector additions: low limits for oven zones (Z1 160, Z2 165) and a rate rule for press vibration (2.0 per 30 s) so a sudden jump differs from a slow trend. SensorAgent search words are now direction-aware (rising / falling). Two runbooks reworded so word-match ties resolve correctly (oven_low_temperature, sudden_vibration). Water supply-side location text is now "pump / supply side (at or before P1)".
- MON-02 ground-truth problem renamed to "Sensor value stuck / out of range" to match the catalogue exactly.
- Whole suite: 197 passed, 93 skipped.

## What was built after M5 ("live operation")
- `agents/dispatcher.py`: `Dispatcher(router, wait_s=180, gap_s=1800, runner=None, store=None)`. Critical alerts go to the agent at once. Others wait 180 s and are grouped per (system, asset). Later alerts on an already-reported incident give an "update" with the same incident id. A power incident holds non-critical hand-overs up to 300 s so cross-system merging can happen (PWR-01's initial report now arrives at about +320 s, not +200 s). `agents/pipeline.py: run_live()` drives it from a reading stream.
- `agents/runner.py`: `PriorityRunner(workers=4)`: parallel agents, critical jobs jump the queue, a running job is never interrupted.
- `agents/correlation.py` + `agents/cross_system_agent.py` + runbooks in `agents/runbooks/cross_system/`: 3 or more systems failing within 300 s of a power incident become ONE "cross-system" incident with a timeline. Scenarios PWR-03 (feeder outage) and XSY-01 added.
- `agents/monitoring_agent.py` + `monitoring_config.py`: frozen sensors always start in monitoring; a neighbour check (are neighbours still moving?) gives sensor_fault / common_cause / unknown. This RESOLVES the earlier stuck-sensor routing decision.
- Detector alerts now carry `severity` (oven high limits and feeder-low are critical).
- `agents/report_store.py` (SQLite, versions per incident, approve/reject once), `agents/report_view.py` (HTML-escaped page), `scripts/serve_reports.py` (127.0.0.1 only, Approve/Reject forms).
- Report location is always the code's; if the LLM names a different place `Report.warnings` records it.
- LLM connectors, all `complete(prompt) -> str`: `agents/open_llm.py` (`OpenLLM`: any OpenAI-compatible server; presets `.groq()` (GROQ_API_KEY, default model `openai/gpt-oss-120b`, verified live) and `.grok()` (xAI, XAI_API_KEY, NOT verified live), default is local Ollama) and `agents/anthropic_llm.py` (Claude, stub-tested only, never run live). Keys come from the environment or a git-ignored `.env` (`agents/env.py`, template `.env.example`); never in code.
- `scripts/run_demo.py <scenario> --llm fake|open|groq|grok|real`: runs the whole live chain and saves reports. Verified live with Groq on WTR-01 and XSY-01: correct location and sensible steps.
- Whole suite: 315 passed, 92 skipped (91 unsimulated scenarios plus 1 live Claude test needing a key).

## Coverage (12 of 103 simulated)
Water 3/12, Electricity 3/13, Cross-System 1/?, Temperature 2/10, Machinery 2/12, Monitoring 1/8, all other systems 0 (Compressed Air, HVAC, Boiler & Steam, Gas & Fuel, Fire & Safety, Wastewater, Cross-System).
Likely blockers for the other 93 (heuristic): 42 need more numeric sensors, 38 need on/off or status signals (pump running, breaker open, alarm active), 8 need non-sensor data (heartbeat, logs, registers), 5 need cross-system correlation. 12 of the 15 still-missing CRITICAL scenarios need status signals.

## Status and open items
- M1 to M5 and the live-operation work are committed on main.
- Stuck-sensor routing is decided: frozen sensors go to monitoring, whose neighbour check decides the wording. The catalogue still lists other agents for WTR-12 / TMP-10.
- Catalogue detection rules differ from ours; all are marked "calibrate". Examples: MON-02 says variance 0 for 30 min (ours alerts after 5 min); PWR-01 says kW > 130% of 15-min rolling average (ours is a fixed limit of 230 plus a rate rule); MCH-08 says vibration up 20% per week (ours uses a limit of 4.5). Align when engineers review.
- LLM provider is the user's choice (they use Groq's free tier). Layer C tests (real-LLM answer quality over many scenarios) are NOT written; only 2 scenarios were checked by eye. Small open models may break the JSON format; the agent then falls back to a code-only report.
- No Utilities or Safety agents yet (24 and 13 catalogue scenarios); the router has no entry for them, so those incidents would get a flagged "no agent" report.
- The simulator only makes numeric sensor values. It cannot yet produce status/boolean signals, missing-data (heartbeat) signals or cross-system events.
- RAG is plain word matching; ties are decided by file order, so runbook wording matters. Embeddings would be sturdier. It also returns the top 2 even if the 2nd is only loosely related.
- Fake-LLM tests check the plumbing (right facts and runbook reach the prompt, no answer key leaks, output parsed), NOT real LLM quality.
- Thresholds, runbooks, gaps and sizes are example values. The user planned to send the spreadsheet to maintenance, utilities, electrical and safety engineers for review.
- `docs/project-overview.html` explains the project for newcomers; keep its roadmap statuses current.

## Next step
Grow coverage, biggest unlock first: (0) Write layer C tests with a real LLM and measure quality across all simulated scenarios. (1) teach the simulator STATUS signals (on/off, open/closed, alarm active, mode) and MISSING-DATA / heartbeat signals, with detector rules for them (state change without command, no data for N minutes). That unlocks most of the 38 + 8 pending scenarios, including most critical ones (PWR-03, PWR-09, GAS-01, FIR-01 ...). (2) Add Utilities and Safety agents with runbooks and register them in `build_router`. (3) Add scenarios in batches, one catalogue system at a time, one row each in `tests/expectations.py`; watch the skip count fall (`pytest -q`). (4) More cross-system patterns beyond XSY-01. Then M6 (real-data readiness) and picking the LLM provider.
