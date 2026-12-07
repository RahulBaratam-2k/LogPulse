"""
scripts/make_fixtures.py
Member 5 (Shreya) - Module 1E

Builds the Day-1 fixtures everyone else codes against, matching the REAL
pydantic schemas in logpulse/schemas.py (not a generic guess):

    tests/fixtures/sample_parsed_logs.jsonl   (ParsedLog records)
    tests/fixtures/sample_summary.json        (DatasetSummary)
    tests/fixtures/sample_anomalies.json      (EarlyAnomaly alerts)
    tests/fixtures/sample_metrics.json        (MetricPoint list, for 1D dashboard)

Run it with:
    python scripts/make_fixtures.py
"""

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from logpulse.schemas import (  # noqa: E402
    DatasetSummary,
    EarlyAnomaly,
    Evidence,
    MessageStat,
    MetricPoint,
    ParsedLog,
    ServiceStat,
    SignalScore,
    TimeRange,
)

STRUCTURED_CSV = ROOT / "data" / "raw" / "OpenStack_2k_log_structured.csv"
FIXTURES_DIR = ROOT / "tests" / "fixtures"
FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

N_SAMPLE_LINES = 2000  # whole 2k sample - still no ERROR lines, but spans several time buckets

REQ_ID_RE = re.compile(r"(req-[0-9a-fA-F-]+)")
INSTANCE_RE = re.compile(r"\[instance:\s*([0-9a-fA-F-]+)\]")
WSGI_RE = re.compile(
    r'"(?P<method>[A-Z]+)\s+(?P<path>\S+)\s+HTTP/[\d.]+"\s+status:\s*(?P<status>\d+)\s+'
    r'len:\s*(?P<len>\d+)\s+time:\s*(?P<time>[\d.]+)'
)


def service_from_logrecord(logrecord: str) -> str:
    """'nova-api.log.1.2017-05-16_13:53:08' -> 'nova-api'"""
    return logrecord.split(".log")[0]


def to_parsed_log(row: dict, line_no: int) -> ParsedLog:
    timestamp = f"{row['Date']}T{row['Time']}"
    service = service_from_logrecord(row["Logrecord"])
    component = row["Component"]
    level = row["Level"]
    content = row["Content"].strip()
    pid = int(row["Pid"]) if row.get("Pid") else None

    req_match = REQ_ID_RE.search(row.get("ADDR", "") or "")
    request_id = req_match.group(1) if req_match else None

    inst_match = INSTANCE_RE.search(content)
    instance_id = inst_match.group(1) if inst_match else None

    http_method = http_path = None
    http_status = response_len = None
    response_time_s = None
    wsgi_match = WSGI_RE.search(content)
    if wsgi_match:
        http_method = wsgi_match.group("method")
        http_path = wsgi_match.group("path")
        http_status = int(wsgi_match.group("status"))
        response_len = int(wsgi_match.group("len"))
        response_time_s = float(wsgi_match.group("time"))

    return ParsedLog(
        timestamp=timestamp,
        service=service,
        level=level,
        message=content,
        component=component,
        pid=pid,
        request_id=request_id,
        instance_id=instance_id,
        http_method=http_method,
        http_path=http_path,
        http_status=http_status,
        response_len=response_len,
        response_time_s=response_time_s,
        dataset_split="normal",  # this sample slice is all from the normal file
        source_file=row["Logrecord"],
        line_no=line_no,
    )


def build_parsed_logs_fixture():
    with open(STRUCTURED_CSV, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [row for _, row in zip(range(N_SAMPLE_LINES), reader)]

    parsed = [to_parsed_log(r, i + 1) for i, r in enumerate(rows)]

    out_path = FIXTURES_DIR / "sample_parsed_logs.jsonl"
    with open(out_path, "w", encoding="utf-8") as f:
        for record in parsed:
            f.write(record.model_dump_json() + "\n")

    print(f"wrote {len(parsed)} ParsedLog records -> {out_path}")
    return parsed


def build_summary_fixture(parsed_logs):
    services = Counter(r.service for r in parsed_logs)
    levels = Counter(r.level for r in parsed_logs)
    splits = Counter(r.dataset_split for r in parsed_logs)

    error_counts = defaultdict(int)
    warn_counts = defaultdict(int)
    for r in parsed_logs:
        if r.level in ("ERROR", "CRITICAL"):
            error_counts[r.service] += 1
        elif r.level == "WARNING":
            warn_counts[r.service] += 1

    top_services = [
        ServiceStat(
            service=svc,
            count=cnt,
            error_count=error_counts.get(svc, 0),
            warning_count=warn_counts.get(svc, 0),
        )
        for svc, cnt in services.most_common(5)
    ]

    error_like = [r for r in parsed_logs if r.level in ("ERROR", "CRITICAL")]
    warn_like = [r for r in parsed_logs if r.level == "WARNING"]
    worst = error_like if error_like else warn_like
    msg_services = defaultdict(set)
    for r in worst:
        msg_services[r.message].add(r.service)
    top_msgs = Counter(r.message for r in worst).most_common(3)
    top_error_messages = [
        MessageStat(
            message=msg,
            count=cnt,
            level=(worst[0].level if worst else "WARNING"),
            services=sorted(msg_services[msg]),
        )
        for msg, cnt in top_msgs
    ]

    timestamps = sorted(r.timestamp for r in parsed_logs)
    instance_ids = {r.instance_id for r in parsed_logs if r.instance_id}
    request_ids = {r.request_id for r in parsed_logs if r.request_id}

    summary = DatasetSummary(
        generated_at=datetime.now(timezone.utc),
        total_records=len(parsed_logs),
        malformed_lines=0,
        time_range=TimeRange(start=timestamps[0], end=timestamps[-1]) if timestamps else None,
        split_counts=dict(splits),
        level_counts=dict(levels),
        top_services=top_services,
        top_error_messages=top_error_messages,
        distinct_instances=len(instance_ids),
        distinct_requests=len(request_ids),
    )

    out_path = FIXTURES_DIR / "sample_summary.json"
    out_path.write_text(summary.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"wrote DatasetSummary -> {out_path}")
    return summary


def build_anomalies_fixture(parsed_logs):
    """
    Built from the REAL imagecache WARNING burst in the sample slice
    (service=nova-compute, component=nova.virt.libvirt.imagecache), not
    invented. The baseline (mean/std) is still hard-coded, not learned from
    rolling history - say this out loud at checkpoint.
    """
    imagecache_warnings = [
        r for r in parsed_logs
        if r.component == "nova.virt.libvirt.imagecache" and r.level == "WARNING"
    ]
    if not imagecache_warnings:
        print("No imagecache WARNING lines in this slice - widen N_SAMPLE_LINES.")
        return []

    imagecache_warnings.sort(key=lambda r: r.timestamp)
    window_start = imagecache_warnings[0].timestamp
    window_end = window_start + timedelta(minutes=5)

    # Only count warnings that actually fall inside the 5-minute window we
    # declare - with a wider sample slice, later warnings land outside it.
    in_window = [r for r in imagecache_warnings if window_start <= r.timestamp < window_end]

    evidence = [
        Evidence(
            timestamp=r.timestamp,
            service=r.service,
            level=r.level,
            message=r.message,
            instance_id=r.instance_id,
            request_id=r.request_id,
            source_file=r.source_file,
            line_no=r.line_no,
        )
        for r in in_window[:5]
    ]

    observed_count = len(in_window)  # WARNING lines inside this 5-min window
    baseline_mean = 1.2
    baseline_std = 0.6
    z = (observed_count - baseline_mean) / baseline_std

    anomaly = EarlyAnomaly(
        anomaly_id=f"nova-compute-{window_start.isoformat()}",
        window_start=window_start,
        window_end=window_end,
        window_size_s=300,
        service="nova-compute",
        signals=[
            SignalScore(
                signal="service_burst",
                observed=observed_count,
                baseline_mean=baseline_mean,
                baseline_std=baseline_std,
                z_score=round(z, 2),
            )
        ],
        score=0.87,
        severity="medium",
        summary=(
            f"nova-compute / imagecache WARNING count ({observed_count}/5min) "
            f"is well above its baseline ({baseline_mean}/5min)"
        ),
        instance_ids=[],
        evidence=evidence,
        dataset_split="normal",
    )
    out_path = FIXTURES_DIR / "sample_anomalies.json"
    out_path.write_text(
        json.dumps([json.loads(anomaly.model_dump_json())], indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote 1 EarlyAnomaly record -> {out_path}")
    return [anomaly]


def build_metrics_fixture(parsed_logs):
    """5-minute buckets, system-wide (service=None), for 1D's trend charts."""
    buckets = defaultdict(list)
    for r in parsed_logs:
        bucket_start = r.timestamp.replace(second=0, microsecond=0)
        bucket_start -= timedelta(minutes=bucket_start.minute % 5)
        buckets[bucket_start].append(r)

    points = []
    for start, records in sorted(buckets.items()):
        errors = sum(1 for r in records if r.level in ("ERROR", "CRITICAL"))
        warnings = sum(1 for r in records if r.level == "WARNING")
        response_times = [r.response_time_s for r in records if r.response_time_s is not None]
        avg_rt = sum(response_times) / len(response_times) if response_times else None
        p95_rt = sorted(response_times)[int(0.95 * len(response_times))] if response_times else None

        points.append(
            MetricPoint(
                window_start=start,
                window_size_s=300,
                service=None,
                total=len(records),
                error_count=errors,
                warning_count=warnings,
                avg_response_time_s=avg_rt,
                p95_response_time_s=p95_rt,
                dataset_split="normal",
            )
        )

    out_path = FIXTURES_DIR / "sample_metrics.json"
    out_path.write_text(
        json.dumps([json.loads(p.model_dump_json()) for p in points], indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {len(points)} MetricPoint record(s) -> {out_path}")
    return points


if __name__ == "__main__":
    parsed_logs = build_parsed_logs_fixture()
    build_summary_fixture(parsed_logs)
    build_anomalies_fixture(parsed_logs)
    build_metrics_fixture(parsed_logs)
    print("\nDone. Four fixtures are in tests/fixtures/ - ship your PR with these.")
