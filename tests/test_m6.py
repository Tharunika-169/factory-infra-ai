"""M6: real-data readiness: feed parsing, the historian, the live monitor, rules in JSON,
the review sheets, the LLM evaluator and the report page token."""
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

import pytest

from agents.dispatcher import Dispatcher
from agents.evaluation import evaluate, summarize
from agents.feed import CsvTail, FeedParser, load_tag_map, read_csv, write_csv
from agents.historian import SqliteHistorian
from agents.live import LiveMonitor
from agents.llm import FakeLLM
from agents.report_store import ReportStore
from agents.router import build_router
from detector.config import load_rules, rules_from_json, rules_to_json, save_rules
from detector.detector import Detector, detect
from detector.rules import default_rules
from scripts.serve_reports import make_server
from simulator.scenarios import run_scenario
from tests.expectations import EXPECTED
from tests.fakes import diagnose_generic

T0 = "2026-01-05T09:00:00"


# ---------- feed parsing ----------

def test_a_csv_round_trip_gives_the_same_readings(tmp_path):
    run = run_scenario("AIR-01", seed=0)
    path = tmp_path / "feed.csv"
    write_csv(run.readings, path)
    parser = FeedParser()
    back = read_csv(path, parser)
    assert len(back) == len(run.readings) and parser.stats.dropped == 0
    assert {(r.timestamp, r.sensor_id, r.value) for r in back} == {(r.timestamp, r.sensor_id, r.value) for r in run.readings}


def test_bad_rows_are_dropped_and_counted_not_passed_on():
    p = FeedParser()
    rows = [(T0, "AIR-HDR-P", "6.8"), (T0, "AIR-HDR-P", "6.9"),               # duplicate time
            ("2026-01-05T08:59:00", "AIR-HDR-P", "6.8"),                      # out of order
            ("2026-01-05T09:00:10", "AIR-HDR-P", "nan"), ("2026-01-05T09:00:10", "AIR-HDR-P", "abc"),
            ("yesterday", "AIR-HDR-P", "6.8"), (T0, "NOT-A-TAG", "1")]
    good = p.parse(rows)
    assert len(good) == 1 and good[0].value == 6.8
    s = p.stats
    assert (s.accepted, s.duplicate, s.out_of_order, s.bad_value, s.bad_timestamp, s.unknown_tag) == (1, 1, 1, 2, 1, 1)
    assert s.unknown_tags == {"NOT-A-TAG"} and "dropped" in s.summary()


def test_tag_map_renames_and_converts_units(tmp_path):
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps({"PLC1.PT101": {"sensor_id": "AIR-HDR-P", "scale": 0.01, "offset": 0.0}}))
    p = FeedParser(tag_map=load_tag_map(mapping))
    r = p.parse([(T0, "PLC1.PT101", "680")])[0]            # the PLC reports kPa-ish hundredths of a bar
    assert r.sensor_id == "AIR-HDR-P" and r.value == pytest.approx(6.8) and r.system == "utilities"
    mapping.write_text(json.dumps({"X": {"scale": 1}}))
    with pytest.raises(ValueError):
        load_tag_map(mapping)


def test_csv_tail_reads_only_new_complete_lines(tmp_path):
    path = tmp_path / "live.csv"
    tail = CsvTail(path, FeedParser())
    assert tail.poll() == []                                           # file not there yet
    path.write_text("timestamp,tag,value\n2026-01-05T09:00:00,AIR-HDR-P,6.8\n2026-01-05T09:00:10,AIR-HDR")
    assert len(tail.poll()) == 1                                       # half-written line waits
    with open(path, "a") as f:
        f.write("-P,6.7\n2026-01-05T09:00:20,AIR-HDR-P,6.6\n")
    got = tail.poll()
    assert [r.value for r in got] == [6.7, 6.6] and tail.poll() == []


# ---------- historian ----------

def test_historian_answers_window_queries_like_the_in_memory_source():
    run = run_scenario("PWR-03", seed=0)
    h = SqliteHistorian()
    h.append(run.readings)
    start = run.truth.fault_start
    got = h.window("PWR-FEEDER2-KW", start - timedelta(minutes=5), start + timedelta(minutes=5))
    from agents.data_source import ListDataSource
    assert got == ListDataSource(run.readings).window("PWR-FEEDER2-KW", start - timedelta(minutes=5), start + timedelta(minutes=5))
    assert len(got) == 61


def test_historian_forgets_old_data_and_survives_a_restart(tmp_path):
    run = run_scenario("AIR-01", seed=0, duration_s=3 * 3600)
    path = str(tmp_path / "h.db")
    h = SqliteHistorian(path, keep_days=1 / 24)           # keep one hour
    h.append(run.readings)
    first = run.readings[0].timestamp
    assert h.window("AIR-HDR-P", first, first + timedelta(minutes=30)) == []
    assert len(SqliteHistorian(path, keep_days=1).window("AIR-HDR-P", first, first + timedelta(hours=3))) > 0


# ---------- live monitor ----------

def _monitor(tmp_path, readings_source=None):
    historian = SqliteHistorian()
    store = ReportStore()
    router = build_router(FakeLLM(diagnose_generic), historian)
    return LiveMonitor(Detector(), Dispatcher(router, store=store), historian), store


@pytest.mark.parametrize("scenario", ["WTR-01", "AIR-01", "XSY-01"])
def test_live_monitor_in_small_batches_gives_the_same_answer_as_a_replay(scenario, tmp_path):
    run = run_scenario(scenario, seed=0)
    monitor, store = _monitor(tmp_path)
    for i in range(0, len(run.readings), 500):                       # data arrives in chunks
        monitor.process(run.readings[i:i + 500])
    monitor.finish()
    final = monitor.dispatches[-1].report
    assert final.location == run.truth.location and final.system == run.truth.system
    assert len(store.list()) == len(monitor.dispatches) >= 1


def test_monitor_end_to_end_from_a_file(tmp_path):
    run = run_scenario("GAS-01", seed=0)
    feed = tmp_path / "plant.csv"
    write_csv(run.readings, feed)
    monitor, store = _monitor(tmp_path)
    parser = FeedParser()
    monitor.process(CsvTail(feed, parser).poll())
    monitor.finish()
    rows = store.list()
    assert rows and rows[0]["system"] == "safety" and rows[0]["status"] == "pending"
    assert rows[-1]["reason"] == "critical" or rows[0]["reason"] == "critical"


def test_monitor_with_nothing_to_do_is_quiet():
    monitor, store = _monitor(None)
    monitor.process([])
    assert monitor.finish() == [] and store.list() == []


# ---------- rules in JSON ----------

def test_rules_survive_a_json_round_trip(tmp_path):
    path = tmp_path / "rules.json"
    save_rules(default_rules(), path)
    assert load_rules(path) == default_rules()


def test_a_tuned_rule_changes_what_the_detector_does(tmp_path):
    run = run_scenario("PWR-12", seed=0)
    data = rules_to_json(default_rules())
    for r in data:
        if r["sensor_id"] == "PWR-TX1-WINDING-T":
            r["limit"] = 200.0                         # an engineer raises the limit out of reach
    assert detect(run.readings, rules_from_json(data)) == []
    assert detect(run.readings) != []


@pytest.mark.parametrize("bad", [
    {"sensor_id": "A", "kind": "sideways", "limit": 1},
    {"sensor_id": "A", "kind": "high"},
    {"sensor_id": "A", "kind": "high", "limit": 1, "severity": "scary"},
    {"sensor_id": "A", "kind": "nodata"},
    {"sensor_id": "A", "kind": "diff", "limit": 1},
    {"sensor_id": "A", "kind": "high", "limit": 1, "persist_s": -5},
    {"sensor_id": "A", "kind": "high", "limit": 1, "colour": "red"},
    {"kind": "high", "limit": 1},
])
def test_a_wrong_rule_is_refused_at_load_time(bad):
    with pytest.raises(ValueError):
        rules_from_json([bad])


# ---------- the evaluator ----------

def test_evaluator_gives_the_fake_llm_a_full_score():
    scores = [evaluate(s, FakeLLM(diagnose_generic), EXPECTED[s]) for s in ("WTR-01", "XSY-02", "MON-01")]
    assert all(s.passed for s in scores)
    assert "ALL checks passed   : 100.0%" in summarize(scores)


def test_evaluator_catches_a_llm_that_says_nothing_useful():
    garbage = FakeLLM("I am not JSON at all")
    s = evaluate("AIR-01", garbage, EXPECTED["AIR-01"])
    assert not s.json_ok and not s.passed


def test_evaluator_notices_when_the_llm_disagrees_about_the_place():
    liar = FakeLLM(json.dumps({"problem": "p", "location": "Somewhere else", "root_cause": "compressor",
                               "recommended_steps": ["x"]}))
    s = evaluate("AIR-01", liar, EXPECTED["AIR-01"])
    assert s.location_ok and not s.agreed and s.cause_ok


# ---------- report page access token ----------

def test_report_page_needs_the_token_when_one_is_set():
    store = ReportStore()
    from agents.report import Report
    rid = store.save(Report("I1", "water", "p", "l", "c", ("s",), "e", ("r",)))
    server = make_server(store, port=0, token="s3cret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/")
        assert e.value.code == 403
        assert "Approve" in urllib.request.urlopen(base + "/reports?token=s3cret").read().decode()
        data = urllib.parse.urlencode({"id": rid, "decision": "approved", "by": "A"}).encode()
        with pytest.raises(urllib.error.HTTPError):                      # no token: refused
            urllib.request.urlopen(urllib.request.Request(base + "/decide", data=data))
        assert store.get(rid)["status"] == "pending"
        data += b"&token=s3cret"
        urllib.request.urlopen(urllib.request.Request(base + "/decide", data=data))
        assert store.get(rid)["status"] == "approved"
    finally:
        server.shutdown()


def test_review_sheets_are_written_and_have_blank_columns_for_engineers(tmp_path, monkeypatch):
    import csv

    import scripts.review_pack as rp
    monkeypatch.setattr(rp, "OUT", tmp_path)
    rp.main()
    rules = list(csv.DictReader(open(tmp_path / "rules_review.csv")))
    books = list(csv.DictReader(open(tmp_path / "runbooks_review.csv")))
    assert len(rules) == len(default_rules()) and len(books) >= 100
    assert all(r["ENGINEER: confirmed limit"] == "" for r in rules)
    assert all(b["ENGINEER: correct? (yes/no)"] == "" for b in books)
