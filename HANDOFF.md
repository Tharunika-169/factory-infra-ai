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
- M5 End-to-end tests over the catalogue (one test per catalogue ID): DONE, all 103 catalogue scenarios are simulated and pass end to end
- M5+ Live operation (dispatcher, parallel runner, grouping, cross-system, report store and approval page, real LLM connectors): DONE
- M6 Real-data readiness: DONE as far as it can be without the plant: feed parser with data-quality counters, tag map, SQLite historian, always-on monitor, rules in JSON, engineer review sheets, LLM quality evaluator. NOT done: a driver for the plant's own protocol (OPC UA / MQTT / historian API) and the engineers' review itself.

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

## What was built after "live operation": M5 completed, M6
M5 completion (all 103 catalogue scenarios simulated; `pytest` has no scenario skips):
- `simulator/plant.py`: ONE table, one row per remaining scenario (87 rows + 4 cross-system). Each row gives the sensor, normal values, the fault, the detector rule(s), the answer key and the runbook text. From it come the sensors (`build_factory`), the rules (`default_rules`), the scenarios (`SCENARIOS`) and the runbooks (`python -m scripts.build_runbooks`, never overwrites hand-edited files). Status signals are plain numbers (1 = running/healthy, 0 = stopped/tripped; alarms the other way round) with noise 0.
- New fault kind `dropout` (readings stop). New detector rule kinds: `nodata` (no readings for N s) and `diff` (differs from a twin sensor by more than a limit). Status signals need nothing special: a `low`/`high` rule on the 0/1 value.
- New agents/systems: `utilities` (compressed air, HVAC, steam), `safety` (gas, fire), `effluent` (catalogue says Water Agent), `quality` (paint defects, only seen inside a cross-system incident). All are the generic `SensorAgent` with their own runbook folder. `WaterDesk` in `agents/router.py` sends line-3 pressure incidents to `WaterAgent` and every other water incident (pumps, tanks, quality, cooling water) to the generic agent.
- `SensorAgent` now also: puts the LOCATION into the runbook search, judges a step change as "sudden" from the data (no rate rule needed), and describes a silent sensor.
- RAG now weights rare words more (a simple IDF), because ~100 runbooks made plain word counts tie.
- Cross-system: `agents/correlation.py` has `PATTERNS` (cooling -> machine heat XSY-02, air loss -> line stop XSY-03, water quality -> paint defects XSY-04) next to the power rule (XSY-01); the dispatcher links them live (`_link_patterns`). XSY-05 (alarm flood) is one sensor, the alarm rate, handled by the cross-system agent. The cross-system agent orders events by when they BEGAN, not when they were confirmed.
- The twin oven probe `TMP-OVEN-Z1B` exists for TMP-10; TMP-02 and XSY-01 also fault it (a real cooling shows on both probes).

M6 (real-data readiness):
- `agents/feed.py`: `FeedParser` (CSV `timestamp,tag,value`; tag map JSON for the plant's own tag names, scale/offset for units; drops and COUNTS unknown tags, bad values, bad timestamps, duplicates, out-of-order rows in `FeedStats`), `CsvTail` (follows a growing file, reads complete lines only).
- `agents/historian.py`: `SqliteHistorian` (agents read their windows from it; keeps 7 days by default).
- `agents/live.py`: `LiveMonitor` (parser output -> historian -> detector -> dispatcher -> agents -> store; driven by data timestamps). `python -m scripts.monitor --feed file.csv [--follow] --llm groq`.
- `detector/config.py`: rules as JSON with strict validation; `python -m scripts.export_rules` writes `config/rules.json` (124 rules); the monitor takes `--rules`.
- `python -m scripts.review_pack` writes `docs/review/rules_review.csv` and `runbooks_review.csv` with empty ENGINEER columns: THE SHEETS TO SEND TO THE PLANT ENGINEERS.
- `agents/evaluation.py` + `python -m scripts.eval_llm --llm groq`: layer C. Scores a real LLM on every scenario (usable reply, location, retrieved runbook, cause keyword) and writes `docs/llm_eval_<llm>.csv`. The cause check is a keyword floor, not a judge; read the replies too.
- `OpenLLM` retries on 429/5xx; the report page can require a token (`--token` or `REPORTS_TOKEN`).
- Not built on purpose: approving a report does not DO anything to the plant (it only records the decision); (per-person login was added later, see the section below); no OPC UA/MQTT/historian driver (needs the real plant to build and test against).

## What was built after M6: real data, knowledge, safety and operations, housekeeping
Real public data (UCI, CC BY 4.0; NOT car-factory data): `python -m scripts.fetch_real_data` downloads ~110 MB into git-ignored `data/real/` (ZeMA hydraulic test rig with labelled faults, 4 years of household power, building temperature/humidity). `python -m scripts.real_eval` writes `docs/real_data_report.md`; `python -m scripts.real_replay cooler --grade 3` replays real faulty cycles through the whole chain. Findings: regulated signals (mains voltage) work with flat limits (0 false alarms in 6 months); spiky load (household kW) does not (600+ alarms with flat/band limits; a top-quantile limit is quiet but loose); learned daily bands FAILED when the season changed (so `auto_calibrate` only tries bands with >= 90 days of history); hydraulic cooler and leak faults are caught, valve lag 90/80 and accumulator 115/100 are NOT, accumulator 90 is mis-diagnosed as the cooler. Tests of real data skip when `data/real/` is empty.
- Detector: new rule kind `band` (learned normal range per hour of day or hour of week) and an optional `gate` ("SENSOR>0.5": the rule only applies while another sensor satisfies it, e.g. a pump current rule only while the pump is commanded ON). `detector/calibrate.py`: `flat_rules`, `band_rules`, `rate_rule`, `quantile_rules`, `auto_calibrate` (tightest rules quiet on held-back healthy data).
- Simulator: `simulator/realism.py` `roughen()` adds coloured (AR(1)) noise, rare single-reading glitches and quantisation; tests show no false alarms and all sampled faults still caught. Not yet used by default runs.
- Agents' knowledge: RAG has stemming + a small synonym table (fouling/fouled, AC/HVAC, leakage/leak); runbooks may carry a `Signature: SENSOR_IDS` line that adds a retrieval bonus when exactly those sensors alarm; 4 hydraulic runbooks with measured shifts; incident memory (`ReportStore.similar`, `attach_memory(router, store)`): past APPROVED/REJECTED reports for the same system and place go into the LLM prompt; cause->effect links are read from `config/causal_links.json`.
- Safety and operations: `agents/guardrails.py` removes LLM steps that bypass a safety device (with a warning) and marks isolate/lock-out/shut-down steps "needs engineer approval and lock-out/tag-out" (keyword rules, not AI); `agents/resilient_llm.py` circuit breaker (after N failures the LLM is skipped for a cooldown, reports stay code-only); `agents/notify.py` (file / webhook / email, one failing channel never blocks the rest; the dispatcher notifies on critical and cross-system reports; settings via NOTIFY_* env vars); `agents/health.py` + `/health` endpoint + monitor loop that survives errors and warns ONCE when data stops; `agents/users.py` per-person tokens (PBKDF2 hashes) with roles viewer/approver, decisions recorded under the signed-in name, audit table (`ReportStore.log/audit`); `python -m scripts.add_user NAME --role approver`; `python -m scripts.serve_reports --users data/users.json`; `python -m scripts.backup` (SQLite backup API, keeps last N).
- Housekeeping: `make test` runs in parallel (~70 s; serial ~4.5 min), `pytest.ini`, `Makefile`, `.github/workflows/tests.yml`, README refreshed. Suite: 1486 passed, 1 skipped (live Claude test).
- Still not built: approving a report does nothing to the plant; no plant protocol driver; `roughen()` not wired into the default scenarios; the WTR gated rule was not added to the plant table; notifications/auth have only been tested with stubs/local server, never against real Slack/SMTP.

The WEBSITE (`python -m scripts.serve_reports`, default http://127.0.0.1:8765/, local only): `/` dashboard, `/reports` (filters by system/status), `/report?id=N` (one report + Approve/Reject; unsigned users must type a name, errors show a readable page), `/files` (generated AI-check pages from docs/), `/health`. Shared look in `agents/ui.py` (sidebar app layout, status pill on every page). Also `/activity` (audit log). A decision: records name/time/note, supersedes older versions of the same incident, writes an audit line, notifies via NOTIFY_* channels if set, never controls equipment; a rejection note is shown to the AI as a past case. Functional report: `python -m scripts.functional_report` -> docs/functional_report.html (66 cases). Dashboard: `agents/dashboard.py` (auto-refresh); tiles and alert cards are links. Green banner "everything is good" / red banner "N open alerts" (= reports still pending) / amber "no new data"; one tile per system; open alerts in red; a list of every RUN (`runs` table in ReportStore; `run_recorded()` in agents/pipeline.py, one run per monitor batch / demo scenario). `python -m scripts.dashboard_demo [--serve]` fills a separate `data/demo.db` with normal and faulty runs. `python -m scripts.make_report_page` writes a static HTML of full fault reports.

Speed of detection (after M7): `python -m scripts.detection_latency` (seconds from fault start to first / first critical alert; docs/detection_latency.csv). New rule kinds `rise` / `fall` (early warning: climbing / dropping faster than normal within window_s) on the oven zones (6 C in 120 s), transformer winding (4 C in 120 s) and boiler level (6 % in 60 s); critical limits wait 60 s, not 120; HARD limits (`_hard`: oven zones above 190 C) alert on the 2nd consecutive reading (10-20 s, one lone bad reading is ignored on purpose) and are critical. Results: TMP-01 370 s -> 140 s, PWR-12 810 -> 140, STM-02 240 -> 70, PWR-03 critical 120 -> 60; every critical scenario is critical within 3 minutes (tested). The oven now gives TWO critical reports for one incident: the early warning, then an escalation when the limit is truly crossed. All numbers are examples to tune with engineers on real data (a rise rule would also fire on a normal oven heat-up, which the simulator does not model). `python -m scripts.robustness_sweep`: all 103 scenarios x 3 seeds on rough data: 0 missed, 0 alarms before the fault. Groundwork for the public site (not finished, not deployed): `agents/auth.py` (sessions, CSRF value, login limiter), `UserStore.add_with_key / bootstrap_from_env` (FACTORY_USERS). Still to do for hosting: login page + cookie in serve_reports, `--public` mode, Dockerfile, host config, demo feeder.

## Agentic mode (optional, off by default)

- `agents/tools.py` `Toolbox`: read-only tools the LLM may request: `get_readings`, `compare_sensors`, `find_related_sensors`, `search_runbooks`, `past_cases`. Sensor ids are checked against the catalogue; windows, sensor counts and reply sizes are capped.
- `BaseAgent.agentic` / `max_tool_calls` (default 4); `set_agentic(router)`. The LLM replies with JSON `{"tool","args"}` or the final diagnosis; tool output is passed as data. If the LLM fails or never answers, the engineer gets the code-only report.
- Unchanged: code finds the facts first, code's location wins, guardrails check the final steps, nothing can write or act.
- Every request is saved as `Report.trace` (DB column `trace`, auto-migrated) and shown as "Investigation trail" on the report page.
- Answer-checking loop (default, `verify_rounds=2`): `_problems()` (location differs from code, unsafe step, empty fields) -> `_check_and_retry()` tells the LLM what is wrong and asks again; rounds go into `Report.trace`.
- LLM-led (boss) mode (optional, not the default): `BaseAgent.llm_led`, `set_agentic(router, llm_led=True)`, flag `--llm-led`. The prompt has only the alerts (`_boss_prompt`); the LLM searches runbooks and reads data through tools; `Report.location` is the AI's own; `_check_the_ai` adds `AI MISTAKE` warnings (location differs from code, wrong or no runbook, no readings, no answer). The code analysis still runs, but only as the checker. Fake: `tests.fakes.diagnose_boss`.
- Flags: `--agentic` on `run_demo`, `monitor`, `eval_llm`; `--llm fake --agentic` uses a scripted investigator. Tests: `tests/test_agentic.py`.

## Public website (ready, NOT deployed)

- `serve_reports --public` (env: `PORT`, `DATA_DIR`, `FACTORY_USERS`, `DEMO_SEED=1`, `INSECURE_COOKIE=1` for local http): `/login`, `Sessions` cookie, CSRF on `/decide` and `/logout`, `LoginLimiter`, `X-Forwarded-For` trusted, security headers, 20 KB form limit, optional SIMULATED DATA banner.
- `Dockerfile`, `.dockerignore`, `render.yaml`, `docs/DEPLOY.md`. Docker build is untested (not installed here). Real data needs the monitor running next to the site on the same disk: not set up.
- Tests: `tests/test_public_site.py` (19).

## Coverage
All 103 catalogue scenarios are simulated; `python -m scripts.catalogue_coverage` shows 103/103. Remember WHAT that means: each scenario is a synthetic fault on ONE (sometimes two) stand-in signals I invented, caught by an EXAMPLE rule. It proves the chain works; it does not prove the rules or runbooks are right for the real plant.

## Status and open items
- Everything up to and including M5 completion and M6 is built; commit state: see `git log`.
- WTR-12 and TMP-10 are simulated through their "out of physical range" and "differs from twin sensor" branches, so they are water / temperature incidents, not monitoring. A FROZEN flow or temperature sensor still goes to monitoring (MON-02).
- Catalogue detection rules differ from ours; all are marked "calibrate". Examples: MON-02 says variance 0 for 30 min (ours alerts after 5 min); PWR-01 says kW > 130% of 15-min rolling average (ours is a fixed limit plus a rate rule); MCH-08 says +20%/week (ours a limit). Several slow catalogue rules (30 min to 1 h) are shortened to minutes so a 2 h simulation can show them. Align with the engineers' review sheets.
- Combined catalogue conditions ("flow < 1 while pump ON") are simulated on the one signal that shows the effect; combining signals in a rule is not built.
- RAG is word matching with IDF weights; the 2nd runbook returned can be loosely related. Embeddings would be sturdier but are not needed yet.
- Fake-LLM tests check plumbing, not LLM quality. Quality is measured with `scripts.eval_llm` against a real LLM. FIRST RESULT (Groq free tier, `openai/gpt-oss-120b`, seed 0, results in `docs/llm_eval_groq.csv`): 98 of 103 pass all checks. 2 (XSY-02, XSY-03) were never scored: the free tier allows only 100 requests a day (re-run with `--merge XSY-02 XSY-03` after the limit resets). 3 fail the keyword check although the answers were reasonable: STM-07 and TMP-04 (right causes, different words: "fouling" vs "fouled", "AC" vs "air-conditioning") and XSY-05 (the LLM named a different place than the code, so a warning was recorded, and said "common issue" not "common cause"). So: no wrong diagnosis seen, but the keyword check is a rough floor.
- Thresholds, runbooks, gaps and sizes are all EXAMPLES. NEXT HUMAN STEP: send `docs/review/*.csv` to the engineers.
- `docs/project-overview.html` explains the project for newcomers; keep its roadmap statuses current.

## Next step
1. Engineers review `docs/review/rules_review.csv` and `runbooks_review.csv`; put confirmed limits into `config/rules.json`, fix the runbook `.md` files.
2. Get a real export (CSV `timestamp,tag,value`) from the plant historian, write the tag map, run `python -m scripts.monitor --feed export.csv --tag-map map.json --rules config/rules.json --llm groq`, and look at what is dropped (`FeedStats`) and what alarms.
3. When the plant's protocol is known (OPC UA / MQTT / historian API), write a small driver that appends to the same CSV or calls `LiveMonitor.process()`.
4. Keep growing runbooks and rules from real incidents; add combined conditions; consider embeddings for RAG once the runbook set is big.
