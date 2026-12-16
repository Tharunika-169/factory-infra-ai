"""Real-data feed: turns rows from a plant export / historian into Readings, safely.

Row format (CSV with a header):  timestamp,tag,value
    timestamp  ISO 8601, e.g. 2026-01-05T09:00:10
    tag        the plant's own name for the signal (or already our sensor id)
    value      a number

A TAG MAP (JSON) says which of our sensors a plant tag is, and any unit conversion:
    {"PLC1.FT_301.PV": {"sensor_id": "WTR-L3-FLOW", "scale": 1.0, "offset": 0.0}}
If a tag is not in the map it is used as the sensor id directly.

Real data is messy, so bad rows are never allowed to reach the detector. Each is counted in
FeedStats (unknown tag, bad value, duplicate, out of order) so an engineer can see what was dropped.
"""
import csv
import json
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator

from simulator.models import Reading, SensorSpec


@dataclass
class FeedStats:
    accepted: int = 0
    unknown_tag: int = 0
    bad_value: int = 0
    bad_timestamp: int = 0
    duplicate: int = 0
    out_of_order: int = 0
    unknown_tags: set = field(default_factory=set)

    @property
    def dropped(self) -> int:
        return self.unknown_tag + self.bad_value + self.bad_timestamp + self.duplicate + self.out_of_order

    def summary(self) -> str:
        return (f"{self.accepted} accepted, {self.dropped} dropped (unknown tag {self.unknown_tag}, "
                f"bad value {self.bad_value}, bad time {self.bad_timestamp}, duplicate {self.duplicate}, "
                f"out of order {self.out_of_order})")


def load_tag_map(path: str | Path) -> dict[str, dict]:
    data = json.loads(Path(path).read_text())
    for tag, entry in data.items():
        if "sensor_id" not in entry:
            raise ValueError(f"tag map entry {tag!r} has no sensor_id")
    return data


def default_registry() -> dict[str, SensorSpec]:
    """sensor id -> description. In a real plant this comes from the asset register."""
    from simulator.factory import build_factory
    from simulator.realdata import REAL_SENSORS
    return {s.sensor_id: s for s in build_factory() + REAL_SENSORS}


class FeedParser:
    """Stateful, so duplicates and out-of-order rows are noticed across batches."""

    def __init__(self, registry: dict[str, SensorSpec] | None = None, tag_map: dict[str, dict] | None = None,
                 max_age_back_s: int = 0):
        self.registry = registry if registry is not None else default_registry()
        self.tag_map = tag_map or {}
        self.stats = FeedStats()
        self._last_ts: dict[str, datetime] = {}
        self._max_age_back_s = max_age_back_s

    def parse(self, rows: Iterable[tuple[str, str, str]]) -> list[Reading]:
        out = []
        for ts_text, tag, value_text in rows:
            entry = self.tag_map.get(tag, {"sensor_id": tag})
            spec = self.registry.get(entry["sensor_id"])
            if spec is None:
                self.stats.unknown_tag += 1
                self.stats.unknown_tags.add(tag)
                continue
            try:
                ts = datetime.fromisoformat(ts_text.strip())
            except ValueError:
                self.stats.bad_timestamp += 1
                continue
            try:
                value = float(value_text) * entry.get("scale", 1.0) + entry.get("offset", 0.0)
            except (TypeError, ValueError):
                self.stats.bad_value += 1
                continue
            if not math.isfinite(value):
                self.stats.bad_value += 1
                continue
            last = self._last_ts.get(spec.sensor_id)
            if last is not None and ts == last:
                self.stats.duplicate += 1
                continue
            if last is not None and ts < last:
                self.stats.out_of_order += 1
                continue
            self._last_ts[spec.sensor_id] = ts
            self.stats.accepted += 1
            out.append(Reading(ts, spec.sensor_id, spec.system, spec.location, spec.metric, spec.unit,
                               round(value, 6)))
        out.sort(key=lambda r: (r.timestamp, r.sensor_id))
        return out


def read_csv(path: str | Path, parser: FeedParser) -> list[Reading]:
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        return parser.parse((r["timestamp"], r["tag"], r["value"]) for r in reader)


class CsvTail:
    """Follows a CSV file that another program keeps appending to (a simple live feed).

    poll() returns the readings added since the last call. Only complete lines are read, so a
    row that is half written is picked up next time."""

    def __init__(self, path: str | Path, parser: FeedParser):
        self.path, self.parser = Path(path), parser
        self._offset = 0
        self._header: list[str] | None = None

    def poll(self) -> list[Reading]:
        if not self.path.exists():
            return []
        with open(self.path, "rb") as f:
            f.seek(self._offset)
            chunk = f.read()
        end = chunk.rfind(b"\n")
        if end < 0:
            return []
        self._offset += end + 1
        lines = chunk[:end].decode(errors="replace").splitlines()
        if self._header is None and lines:
            self._header = [h.strip() for h in next(csv.reader([lines.pop(0)]))]
        rows = []
        for row in csv.reader(lines):
            if len(row) == len(self._header or []):
                d = dict(zip(self._header, row))
                rows.append((d.get("timestamp", ""), d.get("tag", ""), d.get("value", "")))
        return self.parser.parse(rows)


def write_csv(readings: Iterable[Reading], path: str | Path) -> None:
    """Helper for demos and tests: write readings in the feed format."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "tag", "value"])
        for r in readings:
            w.writerow([r.timestamp.isoformat(), r.sensor_id, r.value])
