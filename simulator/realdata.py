"""REAL measurements from three public datasets (downloaded into data/real/, never committed):

  power       UCI "Individual household electric power consumption" (CC BY 4.0): 1-minute readings,
              4 years, real mains voltage and load with daily and weekly patterns and real gaps.
  building    UCI "Appliances energy prediction" (CC BY 4.0, Candanedo et al.): 10-minute room
              temperature and humidity inside a house, 4.5 months.
  hydraulic   UCI "Condition monitoring of hydraulic systems" (CC BY 4.0, ZeMA gGmbH): a hydraulic
              test rig, 2205 cycles of 60 s with labelled faults (cooler, valve, pump leakage, accumulator).

They are NOT a car factory, but they are real: real noise, real daily cycles, real gaps, real faults.
We use them to (1) calibrate limits from data, (2) count false alarms on data nobody simulated,
(3) check that real faults are detected, and (4) replay them through the whole agent chain.

Download:  python -m scripts.fetch_real_data
"""
import csv
from datetime import datetime, timedelta
from pathlib import Path

from simulator.models import Reading, SensorSpec

ROOT = Path(__file__).resolve().parents[1] / "data" / "real"


def available(name: str) -> bool:
    return {"power": ROOT / "power" / "household_power_consumption.txt",
            "building": ROOT / "building" / "energydata_complete.csv",
            "hydraulic": ROOT / "hydraulic" / "profile.txt"}[name].exists()


# our names for the real signals (so the agents and runbooks can talk about them)
REAL_SENSORS = [
    SensorSpec("REAL-PWR-KW", "electricity", "Site incomer", "site active power", "kW", 1.1, 0.5),
    SensorSpec("REAL-PWR-V", "electricity", "Site incomer", "supply voltage", "V", 240.0, 3.0),
    SensorSpec("REAL-BLD-T", "temperature", "Building room 1", "room temperature", "C", 20.0, 1.0),
    SensorSpec("REAL-BLD-RH", "temperature", "Building room 1", "room humidity", "%", 40.0, 4.0),
] + [SensorSpec(f"REAL-HYD-{n}", "machinery", "Hydraulic test rig", metric, unit, 0.0, 0.0)
     for n, metric, unit in [("PS1", "rig pressure PS1", "bar"), ("PS2", "rig pressure PS2", "bar"),
                             ("PS3", "rig pressure PS3", "bar"), ("EPS1", "rig motor power", "W"),
                             ("FS1", "rig volume flow", "l/min"), ("TS1", "rig oil temperature TS1", "C"),
                             ("TS2", "rig oil temperature TS2", "C"), ("VS1", "rig vibration", "mm/s")]]
REAL_BY_ID = {s.sensor_id: s for s in REAL_SENSORS}


def _reading(ts: datetime, sensor_id: str, value: float) -> Reading:
    s = REAL_BY_ID[sensor_id]
    return Reading(ts, sensor_id, s.system, s.location, s.metric, s.unit, round(value, 4))


def load_power(start: str, end: str, every_min: int = 1) -> list[Reading]:
    """start/end like '2007-01-01'. Rows with a missing value ('?') are skipped: real gaps."""
    lo, hi = datetime.fromisoformat(start), datetime.fromisoformat(end)
    out = []
    with open(ROOT / "power" / "household_power_consumption.txt") as f:
        f.readline()
        for n, line in enumerate(f):
            if n % every_min:
                continue
            d, t, kw, _rp, volt, *_ = line.split(";")
            ts = datetime.strptime(d + " " + t, "%d/%m/%Y %H:%M:%S")
            if ts < lo or ts >= hi:
                continue
            if kw == "?" or volt == "?":
                continue
            out.append(_reading(ts, "REAL-PWR-KW", float(kw)))
            out.append(_reading(ts, "REAL-PWR-V", float(volt)))
    return out


def load_building() -> list[Reading]:
    out = []
    with open(ROOT / "building" / "energydata_complete.csv", newline="") as f:
        for row in csv.DictReader(f):
            ts = datetime.fromisoformat(row["date"])
            out.append(_reading(ts, "REAL-BLD-T", float(row["T1"])))
            out.append(_reading(ts, "REAL-BLD-RH", float(row["RH_1"])))
    return out


# hydraulic: per cycle (60 s) we keep the cycle MEAN of each signal
HYD_FILES = ["PS1", "PS2", "PS3", "EPS1", "FS1", "TS1", "TS2", "VS1"]
HYD_START = datetime(2026, 1, 5, 8, 0, 0)


def hydraulic_profile() -> list[dict]:
    """One dict per cycle: cooler (3/20/100 %), valve (73/80/90/100 %), leak (0/1/2), accumulator (90/100/115/130 bar)."""
    rows = []
    for line in (ROOT / "hydraulic" / "profile.txt").read_text().splitlines():
        c, v, l, a, stable = (int(x) for x in line.split())
        rows.append(dict(cooler=c, valve=v, leak=l, accumulator=a, stable=stable))
    return rows


def hydraulic_means() -> dict[str, list[float]]:
    out = {}
    for name in HYD_FILES:
        with open(ROOT / "hydraulic" / f"{name}.txt") as f:
            out[name] = [sum(v) / len(v) for v in ([float(x) for x in line.split()] for line in f)]
    return out


def hydraulic_readings(cycles: list[int], means: dict[str, list[float]], start: datetime = HYD_START) -> list[Reading]:
    """The chosen cycles, one every 60 s, in the order given (a 'live' feed of the rig)."""
    out = []
    for k, c in enumerate(cycles):
        ts = start + timedelta(seconds=60 * k)
        for name in HYD_FILES:
            out.append(_reading(ts, f"REAL-HYD-{name}", means[name][c]))
    return out


def healthy_cycles(profile: list[dict]) -> list[int]:
    return [i for i, p in enumerate(profile)
            if (p["cooler"], p["valve"], p["leak"], p["accumulator"]) == (100, 100, 0, 130)]


def single_fault_cycles(profile: list[dict], fault: str) -> list[int]:
    """Cycles where ONLY this component is degraded (the others at their best). fault: cooler|valve|leak|accumulator"""
    best = dict(cooler=100, valve=100, leak=0, accumulator=130)
    return [i for i, p in enumerate(profile)
            if p[fault] != best[fault] and all(p[k] == best[k] for k in best if k != fault)]
