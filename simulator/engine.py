"""Generates readings: normal behaviour first, then injected faults on top."""
import math
import random
from functools import lru_cache
from datetime import datetime, timedelta

from simulator.faults import apply_fault
from simulator.models import Fault, Reading, SensorSpec


def normal_values(spec: SensorSpec, start: datetime, n: int, step_s: int,
                  rng: random.Random) -> list[float]:
    """base value + a gentle day/night wave + random jitter."""
    values = []
    for i in range(n):
        t = start + timedelta(seconds=i * step_s)
        hour = t.hour + t.minute / 60
        wave = spec.daily_amplitude * math.sin(2 * math.pi * (hour - 6) / 24)
        v = spec.base * (1 + wave) + rng.gauss(0, spec.noise)
        if spec.min_value is not None:
            v = max(v, spec.min_value)
        if spec.max_value is not None:
            v = min(v, spec.max_value)
        values.append(v)
    return values


@lru_cache(maxsize=4096)
def _cached_normal(spec: SensorSpec, start: datetime, n: int, step_s: int, seed: int) -> tuple[float, ...]:
    return tuple(normal_values(spec, start, n, step_s, random.Random(f"{seed}-{spec.sensor_id}")))


def simulate(sensors: list[SensorSpec], faults: list[Fault], start: datetime,
             duration_s: int, step_s: int, seed: int) -> list[Reading]:
    """Return every reading of every sensor, sorted by time.

    Each sensor gets its own random generator derived from (seed, sensor_id),
    so adding a sensor or a fault never changes the data of other sensors.
    That is what lets a test say 'before the fault, a faulty run equals a normal run'.
    """
    n = duration_s // step_s
    known = {s.sensor_id for s in sensors}
    for f in faults:
        if f.sensor_id not in known:
            raise ValueError(f"fault targets unknown sensor: {f.sensor_id}")

    readings: list[Reading] = []
    for spec in sensors:
        values = list(_cached_normal(spec, start, n, step_s, seed))
        fault_rng = random.Random(f"{seed}-{spec.sensor_id}-faults")
        for f in faults:
            if f.sensor_id == spec.sensor_id:
                values = apply_fault(values, f, spec, step_s, fault_rng)
        for i, v in enumerate(values):
            if v is None:            # a dropout: the sensor sent nothing
                continue
            readings.append(Reading(start + timedelta(seconds=i * step_s),
                                    spec.sensor_id, spec.system, spec.location,
                                    spec.metric, spec.unit, round(v, 3)))
    readings.sort(key=lambda r: (r.timestamp, r.sensor_id))
    return readings
