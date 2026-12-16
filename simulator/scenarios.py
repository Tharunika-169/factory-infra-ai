"""Scenarios: a named problem = faults to inject + the correct answer.

IDs match factory_scenario_catalogue.xlsx. To add a scenario, write one function
and register it in SCENARIOS. Scenarios not listed here are not simulated yet.
"""
from datetime import datetime, timedelta

from simulator.engine import simulate
from simulator.factory import build_factory
from simulator.models import Fault, GroundTruth, SimulationRun
from simulator.plant import plant_scenarios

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
            dict(system="monitoring", problem="Sensor value stuck / out of range",
                 location="Paint oven - zone 1 sensor", root_cause="Failed sensor or wiring fault"))


def _wtr_03(t):
    """Low water pressure: every pressure falls together (pump / supply side), flow drops."""
    faults = [Fault("offset", sid, t, params={"delta": -2.8})
              for sid in ("WTR-L3-P1", "WTR-L3-P2", "WTR-L3-P3", "WTR-L3-P4")]
    faults.append(Fault("offset", "WTR-L3-FLOW", t, params={"delta": -22.0}))
    return faults, dict(system="water", problem="Low water pressure",
                        location="Line 3 - pump / supply side (at or before P1)",
                        root_cause="Pump wear or supply problem upstream of P1")


def _wtr_05(t):
    """Pipe leak: pressure falls after the leak but does NOT build up before it."""
    faults = [Fault("offset", "WTR-L3-P3", t, params={"delta": -1.6}),
              Fault("offset", "WTR-L3-P4", t, params={"delta": -1.6}),
              Fault("offset", "WTR-L3-FLOW", t, params={"delta": -8.0})]
    return faults, dict(system="water", problem="Pipe leak / burst",
                        location="Line 3 - between P2 and P3",
                        root_cause="Leaking joint or burst pipe between P2 and P3")


def _tmp_02(t):
    """Paint oven zone 1 cools 30 C over 5 minutes."""
    # the backup probe in the same zone sees the same cooling
    return ([Fault("drift", z, t, params={"delta": -30.0, "ramp_s": 300}) for z in ("TMP-OVEN-Z1", "TMP-OVEN-Z1B")],
            dict(system="temperature", problem="Paint oven too cold",
                 location="Paint oven - zone 1", root_cause="Burner failure or low gas pressure in zone 1"))


def _mch_01(t):
    """Press vibration jumps and stays high."""
    return ([Fault("offset", "MCH-PRESS1-VIB", t, params={"delta": 5.5})],
            dict(system="machinery", problem="High vibration",
                 location="Press 1 - main bearing",
                 root_cause="Bearing wear, misalignment, imbalance or loose mounting"))


def _pwr_02(t):
    """Feeder 2 load climbs 60 kW over 10 minutes and stays high."""
    return ([Fault("drift", "PWR-FEEDER2-KW", t, params={"delta": 60.0, "ramp_s": 600})],
            dict(system="electricity", problem="Overload on feeder/transformer",
                 location="Feeder 2 (body shop)", root_cause="Too much connected equipment or phase imbalance on feeder 2"))


def _pwr_03(t):
    """Feeder 2 loses supply: power drops to zero and stays there."""
    return ([Fault("set_value", "PWR-FEEDER2-KW", t, params={"value": 0.0})],
            dict(system="electricity", problem="Power outage / grid failure",
                 location="Feeder 2 (body shop)", root_cause="Grid failure or main breaker trip on feeder 2"))


def _xsy_01(t):
    """A power failure ALSO stops the water pumps and the oven burners: three systems alarm."""
    faults = [Fault("set_value", "PWR-FEEDER2-KW", t, params={"value": 0.0}),
              Fault("set_value", "WTR-L3-FLOW", t, params={"value": 0.0})]
    faults += [Fault("set_value", sid, t, params={"value": 0.1})
               for sid in ("WTR-L3-P1", "WTR-L3-P2", "WTR-L3-P3", "WTR-L3-P4")]
    faults += [Fault("drift", z, t, params={"delta": -40.0, "ramp_s": 120})
               for z in ("TMP-OVEN-Z1", "TMP-OVEN-Z1B", "TMP-OVEN-Z2")]
    return faults, dict(system="cross-system", problem="Power failure causing multi-system alarms",
                        location="Multiple systems (earliest event: Feeder 2 (body shop))",
                        root_cause="Power failure on feeder 2 stopping the water pumps and oven burners")


SCENARIOS = {"WTR-01": _wtr_01, "WTR-03": _wtr_03, "WTR-05": _wtr_05,
             "PWR-01": _pwr_01, "PWR-02": _pwr_02, "PWR-03": _pwr_03,
             "TMP-01": _tmp_01, "TMP-02": _tmp_02,
             "MCH-01": _mch_01, "MCH-08": _mch_08, "MON-02": _mon_02,
             "XSY-01": _xsy_01}
SCENARIOS.update(plant_scenarios())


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
