"""Make simulated data behave more like real sensors.

Real data showed three things the plain simulator lacks (see docs/real_data_report.md):
  1. noise is not independent from one reading to the next: it drifts (AR(1) 'coloured' noise),
  2. sensors sometimes send ONE wild reading (a glitch) that the detector must not alarm on,
  3. readings come in steps (the ADC resolution), not as perfect decimals.
Status signals (noise 0) are left alone. Faults injected earlier are untouched: this only
adds roughness on top, per sensor, from its own random generator.
"""
import random
from dataclasses import replace

from simulator.models import Reading, SensorSpec


def roughen(readings: list[Reading], sensors: list[SensorSpec], seed: int = 0, memory: float = 0.9,
            colour: float = 0.5, glitch_rate: float = 0.0005, glitch_size: float = 8.0,
            steps_per_sigma: float = 5.0) -> list[Reading]:
    """Return a new list of readings with coloured noise, rare one-sample glitches and quantisation.

    memory       AR(1) coefficient: how much of the last noise value carries to the next
    colour       size of the extra coloured noise, as a fraction of the sensor's own noise
    glitch_rate  chance per reading of a single wild value
    glitch_size  glitch height in sensor noise units
    """
    noise = {s.sensor_id: s.noise for s in sensors}
    state: dict[str, float] = {}
    held: dict[str, tuple[float, float]] = {}   # sensor -> (last original value, last output): a FROZEN sensor stays frozen
    rngs: dict[str, random.Random] = {}
    drive = (1 - memory ** 2) ** 0.5            # keeps the long-run size of the coloured noise = colour*noise
    out = []
    for r in readings:                          # readings are time ordered, so per-sensor order is kept
        sigma = noise.get(r.sensor_id, 0.0)
        if sigma <= 0:
            out.append(r)
            continue
        rng = rngs.setdefault(r.sensor_id, random.Random(f"{seed}-{r.sensor_id}-realism"))
        previous = held.get(r.sensor_id)
        if previous is not None and previous[0] == r.value:      # the source repeated itself exactly: a stuck sensor
            out.append(replace(r, value=previous[1]))             # real stuck sensors repeat, they do not get new noise
            continue
        x = memory * state.get(r.sensor_id, 0.0) + drive * rng.gauss(0, colour * sigma)
        state[r.sensor_id] = x
        v = r.value + x
        if rng.random() < glitch_rate:
            v += rng.choice((-1, 1)) * glitch_size * sigma
        quantum = sigma / steps_per_sigma
        final = round(round(v / quantum) * quantum, 4)
        held[r.sensor_id] = (r.value, final)
        out.append(replace(r, value=final))
    return out
