"""All 103 scenarios must still be detected on rough, realistic data, with no alarm before the fault."""
import pytest

from scripts.robustness_sweep import check
from simulator.scenarios import SCENARIOS


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
def test_scenario_is_detected_on_rough_data_and_not_before_the_fault(scenario):
    r = check(scenario, seed=0)
    assert r["clean"] and r["rough"] and not r["early"]
    assert r["delay_s"] is None or r["delay_s"] <= 120        # roughness may delay an alert, but not by minutes
