"""Learn detector limits from HEALTHY history instead of guessing them.

Three ways, from simplest to smartest:

  flat_rules   one high and one low limit: median +/- k * (robust spread). Fine for a signal that
               stays put (a regulated pressure).
  band_rules   a normal RANGE for every hour of the day (24 bands) or hour of the week (168).
               Needed when the signal has a daily rhythm (building temperature, site load), because a
               single flat limit is either too loose at night or too tight in the afternoon.
  rate_rule    how fast the signal may change between two readings.

"Robust" spread = 1.4826 * median absolute deviation, so a few spikes in the history do not
stretch the limits. Always keep some history back and check the false alarms on it
(see scripts/real_eval.py): limits that look right on the data they were learned from can still
fail on next month's data.
"""
import statistics
from datetime import datetime

from detector.rules import Rule


def robust_center_spread(values: list[float]) -> tuple[float, float]:
    center = statistics.median(values)
    mad = statistics.median(abs(v - center) for v in values)
    return center, 1.4826 * mad


def flat_rules(sensor_id: str, values: list[float], k: float = 6.0, min_rel: float = 0.01,
               persist_s: int = 120, severity: str = "high") -> list[Rule]:
    center, spread = robust_center_spread(values)
    margin = k * max(spread, min_rel * abs(center) / k if center else 0.0)
    margin = max(margin, min_rel * abs(center))
    return [Rule(sensor_id, "high", round(center + margin, 4), persist_s=persist_s, severity=severity),
            Rule(sensor_id, "low", round(center - margin, 4), persist_s=persist_s, severity=severity)]


def band_rules(sensor_id: str, history: list[tuple[datetime, float]], k: float = 6.0, weekly: bool = False,
               min_rel: float = 0.01, min_samples: int = 20, persist_s: int = 120,
               severity: str = "high") -> list[Rule]:
    bins = 168 if weekly else 24
    index = (lambda ts: ts.weekday() * 24 + ts.hour) if weekly else (lambda ts: ts.hour)
    per_bin: list[list[float]] = [[] for _ in range(bins)]
    for ts, v in history:
        per_bin[index(ts)].append(v)
    all_center, all_spread = robust_center_spread([v for _, v in history])
    floor = max(0.25 * all_spread, min_rel * abs(all_center))     # a quiet hour must not get a razor-thin band
    pairs = []
    for values in per_bin:
        if len(values) < min_samples:
            center, spread = all_center, all_spread
        else:
            center, spread = robust_center_spread(values)
        half = k * max(spread, floor)
        pairs.append((round(center - half, 4), round(center + half, 4)))
    return [Rule(sensor_id, "band", bands=tuple(pairs), persist_s=persist_s, severity=severity)]


def rate_rule(sensor_id: str, values: list[float], k: float = 8.0, window_s: int = 30, persist_s: int = 20,
              severity: str = "high") -> Rule:
    """Largest normal step between neighbouring readings, times a safety factor."""
    steps = [abs(b - a) for a, b in zip(values, values[1:])]
    typical = statistics.median(steps)
    spread = 1.4826 * statistics.median(abs(s - typical) for s in steps)
    return Rule(sensor_id, "rate", round(typical + k * max(spread, 1e-9), 4), window_s=window_s,
                persist_s=persist_s, severity=severity)


def quantile_rules(sensor_id: str, values: list[float], q: float = 0.999, margin: float = 1.1,
                   persist_s: int = 120, severity: str = "high", low: bool = False) -> list[Rule]:
    """For lopsided signals (a site load: mostly low, sometimes high) the 'median +/- spread'
    limits are wrong. Use the top quantile of what was seen, times a safety margin."""
    ordered = sorted(values)
    top = ordered[min(len(ordered) - 1, int(q * len(ordered)))]
    rules = [Rule(sensor_id, "high", round(top * margin, 4), persist_s=persist_s, severity=severity)]
    if low:
        bottom = ordered[int((1 - q) * len(ordered))]
        rules.append(Rule(sensor_id, "low", round(bottom / margin if bottom > 0 else bottom - abs(top) * (margin - 1), 4),
                          persist_s=persist_s, severity=severity))
    return rules


def _count(rules: list[Rule], readings) -> int:
    from detector.detector import detect
    return len(detect(readings, rules))


def _width(rules: list[Rule]) -> float:
    """How loose the rules are: the size of the normal range (smaller = tighter = more sensitive)."""
    widths = []
    for r in rules:
        if r.kind == "band":
            widths.append(sum(hi - lo for lo, hi in r.bands) / len(r.bands))
    highs = [r.limit for r in rules if r.kind == "high"]
    lows = [r.limit for r in rules if r.kind == "low"]
    if highs and lows:
        widths.append(min(highs) - max(lows))
    elif highs:
        widths.append(min(highs))
    return min(widths) if widths else float("inf")


def auto_calibrate(sensor_id: str, readings, max_alarms: int = 2, validation_fraction: float = 1 / 3,
                   persist_s: int = 120, severity: str = "high", min_band_days: int = 90) -> tuple[list[Rule], str]:
    """Pick the TIGHTEST rule set that stays quiet on held-back healthy data.

    readings: Reading objects of ONE sensor, time ordered, all healthy.
    Candidates: flat limits, daily bands, weekly bands, top-quantile limit, each with several k.
    Bands are only tried when the history spans at least `min_band_days`: real data showed that
    bands learned over a few weeks fail when the season changes (a lesson from scripts/real_eval.py).
    The first (1 - validation_fraction) of the history is for learning, the rest for checking:
    a candidate qualifies if it raises at most `max_alarms` there. The winner is then re-learned
    on ALL the history. Returns (rules, a one-line description of what was chosen).
    """
    cut = int(len(readings) * (1 - validation_fraction))
    train, check = readings[:cut], readings[cut:]
    train_pairs = [(r.timestamp, r.value) for r in train]
    train_values = [v for _, v in train_pairs]
    all_pairs = [(r.timestamp, r.value) for r in readings]
    all_values = [v for _, v in all_pairs]

    span_days = (readings[-1].timestamp - readings[0].timestamp).days
    use_bands = span_days >= min_band_days

    def candidates(pairs, values):
        for k in (3, 4, 5, 6, 8, 10, 14):
            yield ("flat", k), flat_rules(sensor_id, values, k=k, persist_s=persist_s, severity=severity)
            if use_bands:
                yield ("daily", k), band_rules(sensor_id, pairs, k=k, persist_s=persist_s, severity=severity)
                yield ("weekly", k), band_rules(sensor_id, pairs, k=k, weekly=True, persist_s=persist_s, severity=severity)
        for q, m in ((0.99, 1.2), (0.999, 1.1), (0.999, 1.3)):
            yield ("quantile", f"{q}x{m}"), quantile_rules(sensor_id, values, q, m, persist_s, severity)

    best = None
    for key, rules in candidates(train_pairs, train_values):
        if _count(rules, check) <= max_alarms:
            width = _width(rules)
            if best is None or width < best[0]:
                best = (width, key)
    if best is None:                              # nothing was quiet enough: take the loosest
        best = (0, ("flat", 14))
    method, k = best[1]
    final = {"flat": lambda: flat_rules(sensor_id, all_values, k=k, persist_s=persist_s, severity=severity),
             "daily": lambda: band_rules(sensor_id, all_pairs, k=k, persist_s=persist_s, severity=severity),
             "weekly": lambda: band_rules(sensor_id, all_pairs, k=k, weekly=True, persist_s=persist_s, severity=severity),
             "quantile": lambda: quantile_rules(sensor_id, all_values, *(float(x) for x in str(k).split("x")),
                                                persist_s, severity)}[method]()
    return final, f"{method} (k={k})"
