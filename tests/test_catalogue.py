"""M5: check our work against the master catalogue of 103 scenarios.

Every catalogue ID gets one test. If we simulate it, the whole chain must give
the right report. If not, the test is SKIPPED with the likely reason, so the
list of what is still missing is always visible (run: pytest -rs).
"""
from collections import Counter

import pytest

from agents.data_source import ListDataSource
from agents.llm import FakeLLM
from agents.router import build_router
from detector.detector import detect
from simulator.catalogue import (PREFIX_SYSTEM, SYSTEM_AGENT, load_catalogue, pending_reason,
                                 summary_totals)
from simulator.scenarios import SCENARIOS, run_scenario
from tests.expectations import EXPECTED
from tests.fakes import diagnose_generic

CATALOGUE = load_catalogue()
BY_ID = {s.id: s for s in CATALOGUE}
SEEDS = [0, 1, 2]


# ---------- the catalogue itself ----------

def test_catalogue_has_103_unique_scenarios():
    assert len(CATALOGUE) == 103 and len(BY_ID) == 103


def test_catalogue_counts_match_its_own_summary_sheet():
    counted = Counter(s.sheet for s in CATALOGUE)
    assert dict(counted) == summary_totals()


# ---------- what we simulate agrees with the catalogue ----------

def test_every_simulated_scenario_exists_in_the_catalogue():
    assert set(SCENARIOS) <= set(BY_ID)
    assert set(EXPECTED) == set(SCENARIOS)


@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS))
def test_simulated_scenario_agrees_with_its_catalogue_row(scenario_id):
    row = BY_ID[scenario_id]
    truth = run_scenario(scenario_id, seed=0).truth
    assert truth.problem == row.name
    assert truth.system == PREFIX_SYSTEM[row.prefix]
    assert SYSTEM_AGENT[truth.system] == row.agent


# ---------- one test per catalogue scenario (103) ----------

@pytest.mark.parametrize("scenario", CATALOGUE, ids=lambda s: s.id)
def test_catalogue_scenario_end_to_end(scenario):
    if scenario.id not in SCENARIOS:
        pytest.skip(f"{scenario.name}: {pending_reason(scenario)}")
    runbook, cause_word = EXPECTED[scenario.id]
    for seed in SEEDS:
        run = run_scenario(scenario.id, seed=seed)
        router = build_router(FakeLLM(diagnose_generic), ListDataSource(run.readings))
        reports = router.handle(detect(run.readings))
        assert len(reports) == 1, f"seed {seed}: {[r.problem for r in reports]}"
        r = reports[0]
        assert r.system == run.truth.system
        assert r.location == run.truth.location
        assert r.runbooks_used[0] == runbook, f"seed {seed}: picked {r.runbooks_used}"
        assert cause_word in r.root_cause.lower()
        assert r.llm_ok and r.needs_approval


# ---------- coverage ----------

def test_every_unsimulated_scenario_has_a_reason():
    pending = [s for s in CATALOGUE if s.id not in SCENARIOS]
    assert len(pending) == 103 - len(SCENARIOS)
    assert all(pending_reason(s) for s in pending)
