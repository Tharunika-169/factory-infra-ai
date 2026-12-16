"""Detection rules per sensor.

ALL LIMITS ARE EXAMPLES ("to tune"). Real plant limits come from engineers later.

kind:       high | low | rate | rise | fall | flatline | nodata | diff | band
limit:      high/low -> the value limit;  rate -> max change (either way) allowed within window_s;
            rise / fall -> max climb / max drop within window_s (early warning before a limit is reached)
window_s:   rate -> look-back time;  flatline -> how long the value must stay frozen;
            nodata -> how long without any reading
other:      diff -> the twin sensor to compare with (alert if they differ by more than limit)
bands:      band -> the learned NORMAL range per hour of the day (24 pairs) or per hour of the week
            (168 pairs, Monday 00:00 first): alert when the value is outside the pair for its hour
gate:       optional condition on ANOTHER sensor, 'SENSOR>0.5' or 'SENSOR<0.5': the rule only
            applies while it is true (e.g. 'pump current low' only while the pump is commanded ON)
persist_s:  condition must hold this long before we alert (avoids false alarms)
clear_s:    condition must be gone this long before the same alert can fire again
"""
from dataclasses import dataclass

THRESHOLD_PERSIST_S = 120   # "abnormal for 2 minutes"
RATE_PERSIST_S = 20         # a sudden jump shows up for only ~30 s, so persist less
FLATLINE_WINDOW_S = 300
CLEAR_S = 120
HARD_LIMIT_PERSIST_S = 10   # a HARD safety limit alerts on the 2nd reading in a row (10-20 s); one lone bad reading is ignored
CRITICAL_PERSIST_S = 60     # a CRITICAL limit waits 1 minute, not 2 (a single glitch lasts one reading, so this is still safe)


@dataclass(frozen=True)
class Rule:
    sensor_id: str
    kind: str
    limit: float | None = None
    window_s: int = 0
    persist_s: int = THRESHOLD_PERSIST_S
    clear_s: int = CLEAR_S
    other: str = ""
    bands: tuple = ()
    gate: str = ""
    severity: str = "high"   # EXAMPLE, from the catalogue; 'critical' skips the dispatcher's wait


def _persist(severity): return CRITICAL_PERSIST_S if severity == "critical" else THRESHOLD_PERSIST_S
def _high(sid, limit, severity="high"): return Rule(sid, "high", limit, persist_s=_persist(severity), severity=severity)
def _low(sid, limit, severity="high"): return Rule(sid, "low", limit, persist_s=_persist(severity), severity=severity)
def _hard(sid, limit):
    """A limit that must never be crossed (e.g. the oven above 190 C, someone changed a setting): critical, near-immediate."""
    return Rule(sid, "high", limit, persist_s=HARD_LIMIT_PERSIST_S, severity="critical")


def _rise(sid, limit, window_s, persist_s=30, severity="critical"):
    return Rule(sid, "rise", limit, window_s=window_s, persist_s=persist_s, severity=severity)
def _rate(sid, limit): return Rule(sid, "rate", limit, window_s=30, persist_s=RATE_PERSIST_S)
def _flat(sid): return Rule(sid, "flatline", window_s=FLATLINE_WINDOW_S, persist_s=0)


def default_rules() -> list[Rule]:
    rules = [
        # water line 3
        _high("WTR-L3-P1", 4.4), _high("WTR-L3-P2", 4.2),
        _low("WTR-L3-P3", 2.5), _low("WTR-L3-P4", 2.2),
        _low("WTR-L3-FLOW", 15.0),
        _rate("WTR-L3-P1", 0.4), _rate("WTR-L3-P2", 0.4),
        _rate("WTR-L3-P3", 0.8), _rate("WTR-L3-P4", 0.8),
        _rate("WTR-L3-FLOW", 15.0),
        # electricity
        _high("PWR-FEEDER2-KW", 230.0), _rate("PWR-FEEDER2-KW", 40.0),
        _low("PWR-FEEDER2-KW", 18.0, "critical"),   # PWR-03 outage is Critical
        # paint oven
        _hard("TMP-OVEN-Z1", 190.0), _hard("TMP-OVEN-Z2", 190.0),   # TMP-01 is Critical: never above 190 C
        _low("TMP-OVEN-Z1", 160.0), _low("TMP-OVEN-Z2", 165.0),
        # early warning: a fast climb is a fault even before the limit is reached (normal noise is under 1 C)
        _rise("TMP-OVEN-Z1", 6.0, 120), _rise("TMP-OVEN-Z2", 6.0, 120),
        # machinery
        _high("MCH-PRESS1-VIB", 4.5), _rate("MCH-PRESS1-VIB", 2.0),
    ]
    sensors = ["WTR-L3-P1", "WTR-L3-P2", "WTR-L3-P3", "WTR-L3-P4", "WTR-L3-FLOW",
               "PWR-FEEDER2-KW", "TMP-OVEN-Z1", "TMP-OVEN-Z2", "MCH-PRESS1-VIB"]
    from simulator.plant import plant_rules   # imported here: plant.py uses Rule from this file
    return rules + [_flat(s) for s in sensors] + plant_rules()
