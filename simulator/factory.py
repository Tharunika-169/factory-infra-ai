"""The pretend factory: which sensors exist and what 'normal' looks like.

Grows over time. Today: a water line, a power feeder, a paint oven, a press.
Water line 3 is laid out in flow order, so a blockage can be located:

   Pump -> [P1] -> [P2] -> [P3] -> [P4] -> machines      (flow meter at the end)

NOTE: all 'normal' numbers here are EXAMPLES. Real plant values replace them later.
"""
from simulator.models import SensorSpec
from simulator.plant import plant_sensors

WATER_PRESSURE_ORDER = ["WTR-L3-P1", "WTR-L3-P2", "WTR-L3-P3", "WTR-L3-P4"]


def build_factory() -> list[SensorSpec]:
    return core_sensors() + plant_sensors()


def core_sensors() -> list[SensorSpec]:
    return [
        # --- water, line 3 ---
        SensorSpec("WTR-L3-P1", "water", "Line 3 - P1 (after pump)", "pressure", "bar", 4.0, 0.05, min_value=0),
        SensorSpec("WTR-L3-P2", "water", "Line 3 - P2", "pressure", "bar", 3.8, 0.05, min_value=0),
        SensorSpec("WTR-L3-P3", "water", "Line 3 - P3", "pressure", "bar", 3.5, 0.05, min_value=0),
        SensorSpec("WTR-L3-P4", "water", "Line 3 - P4", "pressure", "bar", 3.2, 0.05, min_value=0),
        SensorSpec("WTR-L3-FLOW", "water", "Line 3 - outlet flow", "flow", "L/min", 40.0, 1.2, min_value=0),
        # --- electricity ---
        SensorSpec("PWR-FEEDER2-KW", "electricity", "Feeder 2 (body shop)", "power", "kW",
                   180.0, 5.0, daily_amplitude=0.05, min_value=0),
        # --- temperature: paint oven ---
        SensorSpec("TMP-OVEN-Z1", "temperature", "Paint oven - zone 1", "temperature", "C", 175.0, 0.8),
        SensorSpec("TMP-OVEN-Z2", "temperature", "Paint oven - zone 2", "temperature", "C", 180.0, 0.8),
        # --- machinery ---
        SensorSpec("MCH-PRESS1-VIB", "machinery", "Press 1 - main bearing", "vibration", "mm/s",
                   2.5, 0.15, min_value=0),
    ]
