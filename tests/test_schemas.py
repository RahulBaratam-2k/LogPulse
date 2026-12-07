"""Contract tests for the shared Day 1 schemas (PR #1)."""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from logpulse.io import read_json, read_json_list, read_jsonl, write_json, write_jsonl
from logpulse.schemas import DatasetSummary, EarlyAnomaly, MetricPoint, ParsedLog

ROOT = Path(__file__).resolve().parent.parent

API_LINE = dict(
    timestamp="2017-05-16T00:00:00.008",
    service="nova-api",
    level="INFO",
    component="nova.osapi_compute.wsgi.server",
    pid=25746,
    request_id="req-38101a0b-2096-447d-96ea-a692162415ae",
    message='10.11.10.1 "GET /v2/54fadb412c4e40cdbaed9335e4c35a9e/servers/detail HTTP/1.1" status: 200 len: 1893 time: 0.2477829',
    http_method="GET",
    http_path="/v2/54fadb412c4e40cdbaed9335e4c35a9e/servers/detail",
    http_status=200,
    response_len=1893,
    response_time_s=0.2477829,
    dataset_split="normal",
    source_file="openstack_normal1.log",
    line_no=1,
)

COMPUTE_ERROR = dict(
    timestamp="2017-05-16T00:00:04.500",
    service="nova-compute",
    level="ERROR",
    component="nova.compute.manager",
    pid=2931,
    instance_id="b9000564-fe1a-409b-b8cc-1e88b294cd1d",
    message="Instance failed to spawn",
    dataset_split="abnormal",
)


def make_anomaly() -> EarlyAnomaly:
    return EarlyAnomaly(
        anomaly_id="nova-compute-2017-05-16T00:00:00",
        window_start=datetime(2017, 5, 16, 0, 0, 0),
        window_end=datetime(2017, 5, 16, 0, 1, 0),
        window_size_s=60,
        service="nova-compute",
        signals=[
            {"signal": "error_ratio", "observed": 0.4, "baseline_mean": 0.01, "baseline_std": 0.02, "z_score": 19.5}
        ],
        score=0.92,
        severity="high",
        summary="nova-compute error ratio 40x its baseline",
        instance_ids=[COMPUTE_ERROR["instance_id"]],
        evidence=[{k: COMPUTE_ERROR[k] for k in ("timestamp", "service", "level", "message", "instance_id")}],
        dataset_split="abnormal",
    )


def test_parsed_log_minimal_and_full():
    ParsedLog(timestamp="2017-05-16T00:00:00", service="nova-api", level="INFO", message="x")
    log = ParsedLog(**API_LINE)
    assert log.response_time_s == pytest.approx(0.2477829)
    assert log.level == "INFO"


@pytest.mark.parametrize("missing", ["timestamp", "service", "level", "message"])
def test_parsed_log_required_fields(missing):
    data = dict(API_LINE)
    del data[missing]
    with pytest.raises(ValidationError):
        ParsedLog(**data)


def test_unknown_fields_and_bad_values_rejected():
    with pytest.raises(ValidationError):
        ParsedLog(**API_LINE, servce="typo")
    with pytest.raises(ValidationError):
        ParsedLog(**{**API_LINE, "level": "LOUD"})
    with pytest.raises(ValidationError):
        ParsedLog(**{**API_LINE, "dataset_split": "test"})


def test_anomaly_constraints():
    a = make_anomaly()
    assert a.severity == "high"
    with pytest.raises(ValidationError):
        EarlyAnomaly(**{**a.model_dump(), "score": 1.5})
    with pytest.raises(ValidationError):
        EarlyAnomaly(**{**a.model_dump(), "signals": []})


def test_io_round_trip(tmp_path):
    logs = [ParsedLog(**API_LINE), ParsedLog(**COMPUTE_ERROR)]
    assert write_jsonl(tmp_path / "parsed_logs.jsonl", logs) == 2
    assert list(read_jsonl(tmp_path / "parsed_logs.jsonl", ParsedLog)) == logs

    summary = DatasetSummary(
        generated_at=datetime(2026, 12, 7),
        total_records=2,
        time_range={"start": API_LINE["timestamp"], "end": COMPUTE_ERROR["timestamp"]},
        split_counts={"normal": 1, "abnormal": 1},
        level_counts={"INFO": 1, "ERROR": 1},
        top_services=[{"service": "nova-api", "count": 1}, {"service": "nova-compute", "count": 1, "error_count": 1}],
        top_error_messages=[{"message": "Instance failed to spawn", "count": 1, "level": "ERROR", "services": ["nova-compute"]}],
        distinct_instances=1,
        distinct_requests=1,
    )
    write_json(tmp_path / "summary.json", summary)
    assert read_json(tmp_path / "summary.json", DatasetSummary) == summary

    anomalies = [make_anomaly()]
    write_json(tmp_path / "anomalies.json", anomalies)
    assert read_json_list(tmp_path / "anomalies.json", EarlyAnomaly) == anomalies

    metrics = [MetricPoint(window_start=datetime(2017, 5, 16), window_size_s=60, total=120, error_count=3)]
    write_json(tmp_path / "metrics.json", metrics)
    assert read_json_list(tmp_path / "metrics.json", MetricPoint) == metrics


def test_exported_json_schemas_are_up_to_date():
    """Fails if someone edits schemas.py without re-running scripts/export_schemas.py."""
    spec = importlib.util.spec_from_file_location("export_schemas", ROOT / "scripts" / "export_schemas.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name, schema in mod.TARGETS.items():
        path = ROOT / "schemas" / name
        assert path.exists(), f"missing schemas/{name}: run python scripts/export_schemas.py"
        assert json.loads(path.read_text(encoding="utf-8")) == schema, (
            f"schemas/{name} is stale: run python scripts/export_schemas.py"
        )


def test_spawn_time_anomaly_with_lead_time_and_tags():
    a = EarlyAnomaly(
        anomaly_id="spawn-a445709b",
        window_start=datetime(2017, 5, 14, 21, 42, 42),
        window_end=datetime(2017, 5, 14, 21, 43, 56),
        window_size_s=74,
        service="nova-compute",
        signals=[{"signal": "spawn_time", "observed": 50.72, "baseline_mean": 19.79, "baseline_std": 0.6, "z_score": 51.5}],
        score=0.99,
        severity="high",
        summary="VM took 50.7 s to spawn (normal 19.8 s)",
        detected_at=datetime(2017, 5, 14, 21, 43, 5),
        lead_time_s=28.0,
        tags=["labelled"],
    )
    assert a.signals[0].signal == "spawn_time"
    assert MetricPoint(window_start=datetime(2017, 5, 14, 21, 40), window_size_s=300, total=10,
                       spawn_count=2, max_spawn_time_s=50.72).spawn_count == 2
