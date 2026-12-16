"""How each kind of fault changes a sensor's values.

Every function takes the list of normal values and returns a changed copy.
Fault kinds (params in brackets):

  set_value    value jumps to a fixed number            (value, noise_factor=0.1)
  offset       a fixed amount is added: spike or step   (delta)
  drift        slowly ramps up/down, then holds         (delta, ramp_s)
  flatline     sensor freezes on its last good value    ()
  noise_burst  extra jitter, like loose wiring          (factor)
  dropout      readings stop arriving (None = no data)   ()
"""
import random

from simulator.models import Fault, SensorSpec


def _clamp(value: float, spec: SensorSpec) -> float:
    if spec.min_value is not None:
        value = max(value, spec.min_value)
    if spec.max_value is not None:
        value = min(value, spec.max_value)
    return value


def apply_fault(values: list[float | None], fault: Fault, spec: SensorSpec,
                step_s: int, rng: random.Random) -> list[float | None]:
    out = list(values)
    first = fault.start_s // step_s
    last = len(out) if fault.duration_s is None else min(
        len(out), (fault.start_s + fault.duration_s) // step_s)
    held = out[first - 1] if first > 0 else out[0]  # value just before the fault

    for i in range(first, last):
        elapsed = (i - first) * step_s
        v = out[i]
        if fault.kind == "dropout":
            out[i] = None
            continue
        if fault.kind == "set_value":
            target = fault.params["value"]
            v = target + rng.gauss(0, spec.noise * fault.params.get("noise_factor", 0.1))
        elif fault.kind == "offset":
            v = v + fault.params["delta"]
        elif fault.kind == "drift":
            ramp_s = fault.params["ramp_s"]
            v = v + fault.params["delta"] * min(1.0, elapsed / ramp_s)
        elif fault.kind == "flatline":
            v = held
        elif fault.kind == "noise_burst":
            v = v + rng.gauss(0, spec.noise * fault.params["factor"])
        else:
            raise ValueError(f"unknown fault kind: {fault.kind}")
        out[i] = v if fault.kind == "flatline" else _clamp(v, spec)
    return out
