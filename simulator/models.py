"""Plain data containers shared by the whole simulator."""
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class SensorSpec:
    """Describes one sensor and what 'normal' looks like for it."""
    sensor_id: str
    system: str          # water, electricity, temperature, machinery ...
    location: str        # human-readable place, e.g. "Line 3 - P2"
    metric: str          # pressure, flow, temperature ...
    unit: str
    base: float          # the usual value
    noise: float         # standard deviation of random jitter
    daily_amplitude: float = 0.0   # day/night swing, as a fraction of base
    min_value: float | None = None  # physical floor (a flow can't be negative)
    max_value: float | None = None


@dataclass(frozen=True)
class Reading:
    """One measurement from one sensor at one moment."""
    timestamp: datetime
    sensor_id: str
    system: str
    location: str
    metric: str
    unit: str
    value: float


@dataclass(frozen=True)
class Fault:
    """A deliberate problem injected into one sensor's data.

    kind:       set_value | offset | drift | flatline | noise_burst
    start_s:    seconds after the run starts
    duration_s: how long the fault lasts (None = until the end of the run)
    params:     settings for the kind (see faults.py)
    """
    kind: str
    sensor_id: str
    start_s: int
    duration_s: int | None = None
    params: dict = field(default_factory=dict)


@dataclass(frozen=True)
class GroundTruth:
    """The correct answer for a scenario. Detectors and agents are graded against it."""
    scenario_id: str      # matches the ID in factory_scenario_catalogue.xlsx
    system: str
    problem: str
    location: str
    root_cause: str
    fault_start: datetime
    sensors_affected: tuple[str, ...]


@dataclass
class SimulationRun:
    readings: list[Reading]
    truth: GroundTruth | None   # None for a normal (no fault) run
