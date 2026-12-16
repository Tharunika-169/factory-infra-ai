# Shortcuts.  `make help` lists them.
PY = .venv/bin/python
PYTEST = .venv/bin/pytest

help:            ## show this list
	@grep -E '^[a-z-]+:.*##' Makefile | sed 's/:.*##/ -/'

setup:           ## create the virtual environment and install requirements
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

test:            ## all tests, in parallel (about 1 minute)
	$(PYTEST) -q -n auto

test-serial:     ## all tests, one by one (about 4 minutes, easier to debug)
	$(PYTEST) -q

real-data:       ## download the public datasets (about 110 MB) and write docs/real_data_report.md
	$(PY) -m scripts.fetch_real_data && $(PY) -m scripts.real_eval

rules:           ## regenerate config/rules.json from the code
	$(PY) -m scripts.export_rules

review:          ## regenerate the review sheets in docs/review/
	$(PY) -m scripts.review_pack

backup:          ## back up the report and history databases
	$(PY) -m scripts.backup

reports:         ## open the engineer's report page (http://127.0.0.1:8000)
	$(PY) -m scripts.serve_reports

.PHONY: help setup test test-serial real-data rules review backup reports
