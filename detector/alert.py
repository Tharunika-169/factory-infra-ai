"""The Alert: what the detector hands to the router. Made by plain code, never by an LLM."""
from dataclasses import asdict, dataclass
from datetime import datetime


@dataclass(frozen=True)
class Alert:
    alert_id: str
    raised_at: datetime     # when the detector decided to alert (after persistence)
    started_at: datetime    # when the abnormal condition first appeared
    system: str             # water, electricity ... (the router uses this)
    sensor_id: str
    location: str
    metric: str
    unit: str
    rule: str               # high | low | rate | flatline
    value: float            # latest reading
    limit: float | None     # the limit that was crossed (None for flatline)
    message: str
    severity: str = "high"   # critical | high | medium | low (catalogue levels)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["raised_at"] = self.raised_at.isoformat()
        d["started_at"] = self.started_at.isoformat()
        return d
