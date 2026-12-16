"""What the whole chain should produce for each simulated scenario.

To add a scenario: write one function in simulator/scenarios.py, add one row here.
    scenario id -> (runbook the agent should pick FIRST, a word the root cause must contain)
"""
EXPECTED = {
    "WTR-01": ("Water line blockage or closed valve", "strainer"),
    "WTR-03": ("Pump trip or supply failure", "pump"),
    "WTR-05": ("Pipe leak or burst", "leak"),
    "PWR-01": ("Power spike on a feeder", "load"),
    "PWR-03": ("Power outage on a feeder", "breaker"),
    "PWR-02": ("Sustained overload on a feeder", "equipment"),
    "TMP-01": ("Oven zone overheating", "thermocouple"),
    "TMP-02": ("Oven zone too cold", "burner"),
    "MCH-01": ("Sudden vibration jump", "mounting"),
    "MCH-08": ("Bearing wear (vibration trend)", "bearing"),
    "MON-02": ("Stuck (frozen) sensor", "sensor"),
    "XSY-01": ("Power failure causing multi-system alarms", "breaker"),
}


# The scenarios built from the plant table (simulator/plant.py): the first runbook is the one
# named after the catalogue scenario, and the root cause must contain the row's keyword.
def _plant_expectations() -> dict:
    from simulator.catalogue import load_catalogue
    from simulator.plant import SPECS
    names = {c.id: c.name for c in load_catalogue()}
    out = {s.id: (names[s.id], s.word) for s in SPECS}
    out.update({"XSY-02": (names["XSY-02"], "chiller"), "XSY-03": (names["XSY-03"], "compressor"),
                "XSY-04": (names["XSY-04"], "membrane"), "XSY-05": (names["XSY-05"], "common cause")})
    return out


EXPECTED.update(_plant_expectations())
