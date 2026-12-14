"""Scenarios: a named problem = faults to inject + the correct answer.

IDs match factory_scenario_catalogue.xlsx. To add a scenario, write one function
and register it in SCENARIOS. Scenarios not listed here are not simulated yet.
"""
from datetime import datetime, timedelta

from simulator.engine import simulate
from simulator.factory import build_factory
from simulator.models import Fault, GroundTruth, SimulationRun

DEFAULT_START = datetime(2026, 1, 5, 8, 0, 0)   # fixed, so runs are reproducible
DEFAULT_DURATION_S = 2 * 3600
DEFAULT_STEP_S = 10
DEFAULT_FAULT_START_S = 3600                    # fault begins 1 hour in


def _wtr_01(t):
    """Flow stopped / blockage between P2 and P3: upstream pressure builds, downstream collapses."""
    faults = [
        Fault("set_value", "WTR-L3-FLOW", t, params={"value": 0.0}),
        Fault("offset", "WTR-L3-P1", t, params={"delta": 0.6}),
        Fault("offset", "WTR-L3-P2", t, params={"delta": 0.6}),
        Fault("set_value", "WTR-L3-P3", t, params={"value": 0.1}),
        Fault("set_value", "WTR-L3-P4", t, params={"value": 0.1}),
    ]
    return faults, dict(system="water", problem="Flow stopped / blockage",
                        location="Line 3 - between P2 and P3",
                        root_cause="Blocked strainer or closed valve between P2 and P3")


def _pwr_01(t):
    """Power consumption spike for 20 minutes."""
    return ([Fault("offset", "PWR-FEEDER2-KW", t, duration_s=1200, params={"delta": 90.0})],
            dict(system="electricity", problem="Power consumption spike",
                 location="Feeder 2 (body shop)", root_cause="Abnormal load or developing fault on feeder 2"))


def _tmp_01(t):
    """Paint oven zone 2 climbs 40 C over 10 minutes."""
    return ([Fault("drift", "TMP-OVEN-Z2", t, params={"delta": 40.0, "ramp_s": 600})],
            dict(system="temperature", problem="Paint oven too hot",
                 location="Paint oven - zone 2", root_cause="Burner control fault or thermocouple drift"))


def _mch_08(t):
    """Press bearing vibration trends upward (predicted bearing failure)."""
    return ([Fault("drift", "MCH-PRESS1-VIB", t, params={"delta": 6.0, "ramp_s": 2400})],
            dict(system="machinery", problem="Bearing failure (predicted)",
                 location="Press 1 - main bearing", root_cause="Bearing wear or lubrication loss"))


def _mon_02(t):
    """Oven zone 1 sensor freezes on its last value."""
    return ([Fault("flatline", "TMP-OVEN-Z1", t)],
            dict(system="monitoring", problem="Sensor value stuck",
                 location="Paint oven - zone 1 sensor", root_cause="Failed sensor or wiring fault"))


SCENARIOS = {"WTR-01": _wtr_01, "PWR-01": _pwr_01, "TMP-01": _tmp_01,
             "MCH-08": _mch_08, "MON-02": _mon_02}


def run_normal(seed: int = 0, start: datetime = DEFAULT_START,
               duration_s: int = DEFAULT_DURATION_S, step_s: int = DEFAULT_STEP_S) -> SimulationRun:
    """A day-in-the-life with nothing wrong."""
    return SimulationRun(simulate(build_factory(), [], start, duration_s, step_s, seed), None)


def run_scenario(scenario_id: str, seed: int = 0, start: datetime = DEFAULT_START,
                 duration_s: int = DEFAULT_DURATION_S, step_s: int = DEFAULT_STEP_S,
                 fault_start_s: int = DEFAULT_FAULT_START_S) -> SimulationRun:
    """Normal data with the named fault injected at fault_start_s."""
    if scenario_id not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario_id!r}; available: {sorted(SCENARIOS)}")
    faults, info = SCENARIOS[scenario_id](fault_start_s)
    truth = GroundTruth(scenario_id=scenario_id, fault_start=start + timedelta(seconds=fault_start_s),
                        sensors_affected=tuple(sorted({f.sensor_id for f in faults})), **info)
    return SimulationRun(simulate(build_factory(), faults, start, duration_s, step_s, seed), truth)
