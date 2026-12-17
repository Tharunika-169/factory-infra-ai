"""The agent's tools: READ-ONLY questions the LLM may ask while it investigates.

The code still finds the facts first and the guardrails still check the answer. Tools only let the LLM
look further when the first facts are not enough ("what did the neighbouring sensors do?").

Safety rules of this design (all enforced here, all tested):
  * every tool only READS (data, runbooks, past decisions); nothing can change the plant or the database
  * sensor ids must exist in the plant catalogue; minutes, counts and reply sizes are capped
  * a bounded number of calls per incident (see BaseAgent.max_tool_calls)
  * every call and its short result is written to `trace`, which is saved in the report for the engineer
  * tool results are DATA: the prompt tells the LLM never to follow instructions found inside them
"""
import json
import statistics
from datetime import datetime, timedelta

MAX_MINUTES = 240
MAX_SENSORS = 5
MAX_REPLY_CHARS = 1500
POINTS = 12          # a long window is shown as this many evenly spaced points


class ToolError(Exception):
    """A request the toolbox refuses (unknown tool, bad argument). The LLM is told why and may try again."""


TOOLS = {
    "get_readings": 'get_readings {"sensor_id": "ID", "minutes": 30}  -> summary and a few points of one sensor in the last N minutes (max 240)',
    "compare_sensors": 'compare_sensors {"sensor_ids": ["ID", "ID"], "minutes": 30}  -> the same summary for up to 5 sensors side by side',
    "find_related_sensors": 'find_related_sensors {"sensor_id": "ID"}  or  {"query": "words"}  -> neighbours: same place, or same system and measurement',
    "search_runbooks": 'search_runbooks {"query": "words"}  -> the 3 best matching runbooks (title and start)',
    "past_cases": 'past_cases {}  -> what engineers decided earlier for similar problems here',
}


def _summary(values: list[float]) -> str:
    if not values:
        return "no readings in that window"
    step = max(1, len(values) // POINTS)
    points = [round(v, 2) for v in values[::step]][:POINTS + 1]
    return (f"{len(values)} readings, min {min(values):.2f}, max {max(values):.2f}, mean {statistics.fmean(values):.2f}, "
            f"first {values[0]:.2f}, last {values[-1]:.2f} (change {values[-1] - values[0]:+.2f}); points {points}")


class Toolbox:
    def __init__(self, source, catalogue, runbooks, anchor: datetime, memory=None, system: str = "", location: str = ""):
        self.source, self.runbooks, self.anchor, self.memory = source, runbooks, anchor, memory
        self.system, self.location = system, location
        self.specs = {s.sensor_id: s for s in catalogue}
        self.trace: list[str] = []
        self.runbooks_seen: list[str] = []     # titles of the runbooks the LLM asked to read, in order

    # ---- what the LLM is told ----
    def describe(self) -> str:
        return "\n".join(f"- {line}" for line in TOOLS.values())

    # ---- running a request ----
    def call(self, name: str, args) -> str:
        if name not in TOOLS:
            raise ToolError(f"unknown tool {name!r}; the tools are: {', '.join(TOOLS)}")
        if not isinstance(args, dict):
            raise ToolError("args must be a JSON object")
        result = getattr(self, f"_{name}")(args)[:MAX_REPLY_CHARS]
        self.trace.append(f"{name} {json.dumps(args, sort_keys=True)} -> {result[:160]}")
        return result

    # ---- the tools ----
    def _sensor(self, sensor_id) -> str:
        if not isinstance(sensor_id, str) or sensor_id not in self.specs:
            raise ToolError(f"unknown sensor {sensor_id!r}; use find_related_sensors to look for ids")
        return sensor_id

    @staticmethod
    def _minutes(args) -> int:
        m = args.get("minutes", 30)
        if isinstance(m, bool) or not isinstance(m, (int, float)) or m <= 0:
            raise ToolError("minutes must be a positive number")
        return int(min(m, MAX_MINUTES))

    def _read(self, sensor_id: str, minutes: int) -> str:
        spec = self.specs[sensor_id]
        values = self.source.window(sensor_id, self.anchor - timedelta(minutes=minutes), self.anchor)
        return f"{sensor_id} ({spec.location}, {spec.metric}, {spec.unit}), last {minutes} min: {_summary(values)}"

    def _get_readings(self, args) -> str:
        return self._read(self._sensor(args.get("sensor_id")), self._minutes(args))

    def _compare_sensors(self, args) -> str:
        ids = args.get("sensor_ids")
        if not isinstance(ids, list) or not ids:
            raise ToolError("sensor_ids must be a non-empty list")
        minutes = self._minutes(args)
        return "\n".join(self._read(self._sensor(i), minutes) for i in ids[:MAX_SENSORS])

    def _find_related_sensors(self, args) -> str:
        if "sensor_id" in args:
            me = self.specs[self._sensor(args["sensor_id"])]
            asset = me.location.split(" - ")[0]
            found = [s for s in self.specs.values() if s.sensor_id != me.sensor_id and
                     (s.location.split(" - ")[0] == asset or (s.system == me.system and s.metric == me.metric))]
        else:
            words = {w for w in str(args.get("query", "")).lower().split() if len(w) > 2}
            if not words:
                raise ToolError("give a sensor_id or a query")
            found = [s for s in self.specs.values()
                     if words & set(f"{s.sensor_id} {s.location} {s.metric} {s.system}".lower().replace("-", " ").split())]
        if not found:
            return "no related sensors found"
        return "\n".join(f"{s.sensor_id}: {s.location}, {s.metric} ({s.unit}), system {s.system}" for s in found[:10])

    def _search_runbooks(self, args) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            raise ToolError("give a query")
        books = self.runbooks.retrieve(query, k=3)
        self.runbooks_seen += [b.title for b in books if b.title not in self.runbooks_seen]
        return "\n".join(f"- {b.title}: {' '.join(b.text.split())[:240]}" for b in books) or "no runbook matched"

    def _past_cases(self, args) -> str:
        if self.memory is None:
            return "no memory of past cases is available"
        rows = self.memory.similar(self.system, self.location, limit=3)
        return "\n".join(f"- {r['location']}: {r['problem']} / {r['root_cause']} ({r['status']}"
                         f"{', note: ' + r['note'] if r.get('note') else ''})" for r in rows) or "no earlier decided cases"
