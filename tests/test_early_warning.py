"""Tests for Module 1A, the early-warning engine. Synthetic logs, so CI needs no raw data."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from logpulse.early_warning.__main__ import run
from logpulse.early_warning.engine import Z_ALERT, build_metrics, detect, fit_baseline
from logpulse.early_warning.lifecycle import extract_spawns
from logpulse.io import read_json_list, write_jsonl
from logpulse.schemas import EarlyAnomaly, MetricPoint, ParsedLog

FIXTURES = Path(__file__).parent / "fixtures"
T0 = datetime(2017, 5, 16, 0, 0, 0)


def rec(ts, service, message, level="INFO", f="normal1.log", split="normal", **kw) -> ParsedLog:
    return ParsedLog(timestamp=ts, service=service, level=level, message=message,
                     source_file=f, dataset_split=split, **kw)


def vm(start: datetime, instance: str, spawn_s: float, f: str, split: str) -> list[ParsedLog]:
    end = start + timedelta(seconds=spawn_s + 0.6)
    kw = dict(f=f, split=split, instance_id=instance)
    return [
        rec(start, "nova-compute", "Claim successful", **kw),
        rec(start + timedelta(seconds=0.5), "nova-compute", "Creating image", **kw),
        rec(start + timedelta(seconds=10), "nova-compute", "VM Started (Lifecycle Event)", **kw),
        rec(end, "nova-compute", f"Took {spawn_s:.2f} seconds to spawn the instance on the hypervisor.", **kw),
        rec(end + timedelta(seconds=0.2), "nova-compute", "Instance spawned successfully.", **kw),
    ]


def traffic(start: datetime, minutes: int, f: str, split: str, per_min: int = 60,
            rt: float = 0.25, quiet_after: int | None = None) -> list[ParsedLog]:
    out = []
    for m in range(minutes):
        # nova-compute's periodic tasks keep logging even when the API goes quiet
        out.append(rec(start + timedelta(minutes=m), "nova-compute", "Auditing locally available compute resources",
                       f=f, split=split))
        if quiet_after is not None and m >= quiet_after:
            continue
        for k in range(per_min):
            ts = start + timedelta(minutes=m, seconds=k * 60 / per_min)
            out.append(rec(ts, "nova-api", f'"GET /v2/servers HTTP/1.1" status: 200 len: 10 time: {rt}',
                           f=f, split=split, response_time_s=rt + (k % 5) * 0.01))
    return out


def dataset() -> list[ParsedLog]:
    recs = traffic(T0, 120, "normal1.log", "normal")
    for i in range(40):
        recs += vm(T0 + timedelta(minutes=2 * i + 1), f"n1-{i:04d}", 20 + (i % 5) * 0.2, "normal1.log", "normal")
    # A second "day" with one known error at 01:10 and the same error a day later.
    recs.append(rec(T0 + timedelta(minutes=70), "nova-api", "Bad response code while validating token: 503",
                    level="ERROR", f="normal1.log"))
    day2 = T0 + timedelta(days=1)
    recs += traffic(day2, 120, "normal2.log", "normal", quiet_after=90)   # goes quiet for the last 30 min
    recs.append(rec(day2 + timedelta(minutes=70, seconds=1), "nova-api",
                    "Bad response code while validating token: 503", level="ERROR", f="normal2.log"))
    ab = T0 - timedelta(days=2)
    recs += traffic(ab, 60, "abnormal.log", "abnormal")
    recs += vm(ab + timedelta(minutes=5), "slow-vm", 45.0, "abnormal.log", "abnormal")
    recs += vm(ab + timedelta(minutes=8), "ok-vm", 20.1, "abnormal.log", "abnormal")
    return recs


def anomalies_for(recs):
    b = fit_baseline(recs, ["normal1.log"])
    return b, detect(recs, b)


def test_extract_spawns_reads_spawn_time_and_duration():
    spawns = extract_spawns(vm(T0, "abc", 31.5, "x.log", "abnormal"))
    assert len(spawns) == 1 and spawns[0].spawn_s == 31.5
    assert 31 < spawns[0].elapsed_s < 33
    assert len(spawns[0].key_lines()) == 4


def test_slow_spawn_is_flagged_early_and_normal_spawn_is_not():
    _, anomalies = anomalies_for(dataset())
    spawn = [a for a in anomalies if a.signals[0].signal == "spawn_time"]
    assert [a.instance_ids for a in spawn] == [["slow-vm"]]
    a = spawn[0]
    assert a.severity == "high" and a.signals[0].z_score >= Z_ALERT
    assert a.lead_time_s > 10 and a.detected_at < a.window_end      # fires before the spawn finishes
    assert any("Took 45.00 seconds" in e.message for e in a.evidence)


def test_error_fires_and_same_time_every_day_is_tagged_recurring_daily():
    _, anomalies = anomalies_for(dataset())
    errs = [a for a in anomalies if any(s.signal == "error_ratio" for s in a.signals)]
    assert len(errs) == 2
    assert all("recurring_daily" in a.tags for a in errs)
    assert "next expected" in errs[0].summary


def test_service_going_quiet_is_a_log_rate_drop_merged_into_one_alert():
    _, anomalies = anomalies_for(dataset())
    drops = [a for a in anomalies if a.signals[0].signal == "log_rate" and a.signals[0].z_score < 0]
    assert len(drops) == 1
    assert drops[0].window_size_s >= 20 * 60 and "went quiet" in drops[0].summary


def test_steady_normal_traffic_raises_no_window_alerts():
    recs = [r for r in dataset() if r.source_file == "abnormal.log"]
    b = fit_baseline(dataset(), ["normal1.log"])
    windows_only = [a for a in detect(recs, b) if a.signals[0].signal != "spawn_time"]
    assert windows_only == []


def test_scores_stay_in_range_and_ids_are_unique():
    _, anomalies = anomalies_for(dataset())
    assert all(0 <= a.score <= 1 for a in anomalies)
    assert len({a.anomaly_id for a in anomalies}) == len(anomalies)


def test_metrics_count_spawns_per_window():
    metrics = build_metrics(dataset())
    total = [m for m in metrics if m.service is None]
    assert sum(m.spawn_count for m in total) == 42
    assert max(m.max_spawn_time_s or 0 for m in total) == 45.0


def test_run_writes_valid_outputs(tmp_path):
    src = tmp_path / "parsed.jsonl"
    write_jsonl(src, dataset())
    labels = tmp_path / "labels.txt"
    labels.write_text("header\n", encoding="utf-8")
    res = run(src, tmp_path, ["normal1.log"], labels_path=labels)
    assert read_json_list(tmp_path / "anomalies.json", EarlyAnomaly)
    assert read_json_list(tmp_path / "metrics.json", MetricPoint)
    assert json.loads((tmp_path / "baseline.json").read_text())["fit_files"] == ["normal1.log"]
    assert res["evaluation"]["alerts_by_signal"]["spawn_time"] == 1


def test_runs_on_the_checked_in_fixture(tmp_path):
    res = run(FIXTURES / "sample_parsed_logs.jsonl", tmp_path, labels_path=tmp_path / "none.txt")
    assert res["records"] > 1000
    assert read_json_list(tmp_path / "anomalies.json", EarlyAnomaly) is not None
