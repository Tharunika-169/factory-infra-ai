"""Reads data/factory_scenario_catalogue.xlsx (standard library only, no extra install).

The catalogue is the master list of failure scenarios. This module turns it into
plain Python objects so tests and reports can check our work against it.
"""
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "data" / "factory_scenario_catalogue.xlsx"
_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

# catalogue ID prefix -> (our system name, the agent name the catalogue uses)
PREFIX_SYSTEM = {"WTR": "water", "PWR": "electricity", "TMP": "temperature",
                 "MCH": "machinery", "MON": "monitoring", "XSY": "cross-system",
                 "AIR": "utilities", "HVC": "utilities", "STM": "utilities",
                 "GAS": "safety", "FIR": "safety", "EFF": "effluent"}
SYSTEM_AGENT = {"water": "Water Agent", "electricity": "Power Agent", "temperature": "Temperature Agent",
                "machinery": "Machine Agent", "monitoring": "Monitoring Agent",
                "cross-system": "Orchestrator / Router", "utilities": "Utilities Agent",
                "safety": "Safety Agent", "effluent": "Water Agent"}


@dataclass(frozen=True)
class CatalogueScenario:
    id: str
    name: str
    sheet: str
    agent: str
    severity: str
    signals: str
    rule: str

    @property
    def prefix(self) -> str:
        return self.id.split("-")[0]


def _read_sheets(path: Path) -> dict[str, list[list[str]]]:
    z = zipfile.ZipFile(path)
    names = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).find(_M + "sheets")]
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = ["".join(t.text or "" for t in si.iter(_M + "t"))
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(_M + "si")]
    out = {}
    for i, name in enumerate(names, 1):
        rows = []
        for r in ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml")).iter(_M + "row"):
            cells = {}
            for c in r.findall(_M + "c"):
                col = 0
                for ch in re.match(r"[A-Z]+", c.get("r")).group():
                    col = col * 26 + ord(ch) - 64
                v, inline = c.find(_M + "v"), c.find(_M + "is")
                if inline is not None:
                    text = "".join(t.text or "" for t in inline.iter(_M + "t"))
                elif v is None:
                    text = ""
                else:
                    text = shared[int(v.text)] if c.get("t") == "s" else v.text
                cells[col - 1] = text
            rows.append([cells.get(k, "") for k in range(max(cells) + 1)] if cells else [])
        out[name] = rows
    return out


def load_catalogue(path: Path = DEFAULT_PATH) -> list[CatalogueScenario]:
    scenarios = []
    for sheet, rows in _read_sheets(path).items():
        if sheet in ("README", "Summary") or not rows:
            continue
        header = rows[0]
        for row in rows[1:]:
            if not row or not row[0]:
                continue
            x = dict(zip(header, row))
            scenarios.append(CatalogueScenario(
                id=x["ID"], name=x["Scenario"], sheet=sheet, agent=x["Handled by agent"],
                severity=x["Severity"], signals=x["Sensors / signals used"],
                rule=x["Detection rule (EXAMPLE - calibrate)"]))
    return scenarios


def summary_totals(path: Path = DEFAULT_PATH) -> dict[str, int]:
    """sheet name -> scenario count, as written on the catalogue's own Summary sheet."""
    rows = _read_sheets(path)["Summary"]
    return {r[0]: int(r[3]) for r in rows[1:] if r and r[0] and r[0] != "TOTAL"}


# ---- why a scenario is not simulated yet (a HEURISTIC guess from the catalogue text) ----
_NON_SENSOR = re.compile(r"heartbeat|no data|ping|snmp|unreachable|lag|asset register|log\b|calendar|"
                         r"network|due date|unauthori[sz]ed|no response|ingestion|quality finding", re.I)
_STATUS = re.compile(r"status|state|mode|alarm|breaker|trip|relay|panel|door|interlock|flame|"
                     r"fault|run command|e-stop|tripped|switch|pump off", re.I)


def pending_reason(s: CatalogueScenario) -> str:
    text = f"{s.signals} {s.rule}"
    if s.prefix == "XSY":
        return "needs cross-system correlation (several systems at once)"
    if _NON_SENSOR.search(text):
        return "needs non-sensor data (heartbeat, logs, registers, network)"
    if _STATUS.search(text):
        return "needs on/off or status signals (not simulated yet)"
    return "needs more numeric sensors in the simulated factory"
