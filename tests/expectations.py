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
