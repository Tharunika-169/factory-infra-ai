# Factory Infrastructure AI

Detects abnormal conditions in a (simulated) car factory's infrastructure, finds where and why,
and recommends next steps. Built on simulated data first; real data comes after end-to-end tests pass.

## Flow

    simulator -> detector -> router -> agents (live data + RAG + LLM) -> report

## Status

M1-M6 are done (simulator, detector, agents, router, all 103 catalogue scenarios, live operation, real-data
feed). Since then: public real data (docs/real_data_report.md), data-driven calibration, safety and
operations features. Read HANDOFF.md first, then docs/project-overview.html.

## What is where

    simulator/     fake factory (+ realism.py: coloured noise, glitches) and realdata.py (public datasets)
    detector/      rules (high, low, rate, flatline, nodata, diff, band, gate) and calibrate.py
    agents/        dispatcher, router, specialist agents, RAG over runbooks/, guardrails, notify,
                   resilient_llm (circuit breaker), health, users (roles), report_store (+memory, audit)
    config/        rules.json, causal_links.json
    scripts/       monitor, serve_reports, add_user, backup, fetch_real_data, real_eval, eval_llm ...
    tests/         `make test` (1 minute, parallel)

Keys never go in code: put GROQ_API_KEY (or another) in the git-ignored `.env` (template: `.env.example`).
Notification settings (optional): NOTIFY_WEBHOOK_URL, NOTIFY_SMTP_HOST, NOTIFY_EMAIL_TO ...

## M1: simulator

    simulator/models.py     data containers (SensorSpec, Reading, Fault, GroundTruth)
    simulator/factory.py    which sensors exist and their normal values (EXAMPLE numbers)
    simulator/faults.py     fault kinds: set_value, offset, drift, flatline, noise_burst
    simulator/engine.py     normal data + injected faults (deterministic per seed)
    simulator/scenarios.py  scenarios keyed by catalogue ID: WTR-01 PWR-01 TMP-01 MCH-08 MON-02
    simulator/player.py     replay readings like a live feed
    scripts/generate_data.py  write CSV + correct-answer JSON

## Runbook search (hybrid)

BM25 word search always runs. `--embedder hashing|fastembed|gemini` adds meaning-based search and merges the two rankings (Reciprocal Rank Fusion), so "machine is shaking" finds the "vibration" runbook. `fastembed` is a small open-source local model (`pip install fastembed`, ~100 MB); `gemini` uses the free AI Studio key from `.env`.

## Agentic mode (optional)

`--agentic` lets the LLM ask for more data (readings, related sensors, runbooks, past cases) through read-only, capped tools before it answers. Every question is logged on the report as an "Investigation trail". Try: `python -m scripts.run_demo WTR-01 --agentic`.

## The website on the internet

`python -m scripts.serve_reports --public` is the internet-ready mode: sign-in page, session cookie, CSRF check on every approve/reject, wrong-key lockout, security headers. `Dockerfile` and `render.yaml` are ready. Nothing is published until you create the hosting account: see `docs/DEPLOY.md`.

## Answer-checking loop (on by default)

Normal flow: code finds the facts and the runbooks, the LLM writes the answer. Then the code CHECKS the answer (right location? unsafe step? empty fields?). If it is wrong, the LLM is told exactly what is wrong and asked to correct it, at most 2 times (`BaseAgent.verify_rounds`, 0 turns it off). Every round is written to the report's trail. If it is still wrong, the code's location is shown with a warning. A correct answer costs no extra call.

## LLM-led mode ("the AI is the boss")

`--llm-led` (on `run_demo`, `monitor`, `eval_llm`): the prompt holds only the alerts. The LLM must call the tools itself (`search_runbooks`, `get_readings`, ...) and writes the diagnosis; its own location is used. The code decides nothing any more, it only CHECKS the answer and adds `AI MISTAKE` notes to the report: wrong location, wrong or no runbook read, sensor data never read, no usable answer. Guardrails on unsafe steps stay. Try: `python -m scripts.run_demo WTR-01 --llm-led`.

## Run

    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
    .venv/bin/pytest -q
    .venv/bin/python -m scripts.generate_data WTR-01 --seed 3     # -> data/generated/

`data/factory_scenario_catalogue.xlsx` is the draft scenario list (103 scenarios, thresholds are examples).
