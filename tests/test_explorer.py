"""Unit and CLI tests for Module 1C (logpulse.explorer)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from logpulse.explorer import (
    format_summary_report,
    generate_summary,
    load_parsed_logs,
    main,
    mask_message,
    query_logs,
    summarize_components,
    summarize_file,
)
from logpulse.io import read_json, write_jsonl
from logpulse.schemas import DatasetSummary, ParsedLog


def _sample_records() -> list[ParsedLog]:
    return [
        ParsedLog(
            timestamp=datetime(2017, 5, 16, 0, 0, 0, 8000),
            service="nova-api",
            level="INFO",
            component="nova.osapi_compute.wsgi.server",
            pid=25746,
            request_id="req-38101a0b-2096-447d-96ea-a692162415ae",
            message='10.11.10.1 "GET /v2/servers/detail HTTP/1.1" status: 200 len: 1893 time: 0.247',
            http_method="GET",
            http_path="/v2/servers/detail",
            http_status=200,
            response_len=1893,
            response_time_s=0.247,
            dataset_split="normal",
            source_file="openstack_normal1.log",
            line_no=1,
        ),
        ParsedLog(
            timestamp=datetime(2017, 5, 16, 0, 0, 20, 345000),
            service="nova-compute",
            level="WARNING",
            component="nova.virt.libvirt.imagecache",
            pid=2931,
            message="Unknown base file: /var/lib/nova/instances/_base/a489c868f0c37da93b76227c91bb03908ac0e742",
            dataset_split="normal",
            source_file="openstack_normal1.log",
            line_no=2,
        ),
        ParsedLog(
            timestamp=datetime(2017, 5, 16, 0, 1, 5, 100000),
            service="nova-compute",
            level="ERROR",
            component="nova.compute.manager",
            pid=2931,
            request_id="req-aaaaaaaa-1111-2222-3333-444444444444",
            instance_id="b9000564-fe1a-409b-b8cc-1e88b294cd1d",
            message="[instance: b9000564-fe1a-409b-b8cc-1e88b294cd1d] Failed to spawn instance after 12.5 s",
            dataset_split="abnormal",
            source_file="openstack_abnormal.log",
            line_no=10,
        ),
        ParsedLog(
            timestamp=datetime(2017, 5, 16, 0, 1, 15, 200000),
            service="nova-compute",
            level="ERROR",
            component="nova.compute.manager",
            pid=2931,
            request_id="req-bbbbbbbb-1111-2222-3333-444444444444",
            instance_id="c1111111-fe1a-409b-b8cc-1e88b294cd1d",
            message="[instance: c1111111-fe1a-409b-b8cc-1e88b294cd1d] Failed to spawn instance after 18.0 s",
            dataset_split="abnormal",
            source_file="openstack_abnormal.log",
            line_no=11,
        ),
        ParsedLog(
            timestamp=datetime(2017, 5, 16, 0, 2, 0, 0),
            service="nova-scheduler",
            level="CRITICAL",
            component="nova.scheduler.host_manager",
            pid=3100,
            request_id="req-38101a0b-2096-447d-96ea-a692162415ae",
            instance_id="b9000564-fe1a-409b-b8cc-1e88b294cd1d",
            message="No valid host was found from 10.11.10.5",
            dataset_split="abnormal",
            source_file="openstack_abnormal.log",
            line_no=12,
        ),
    ]


def test_mask_message_normalizes_ids_ips_and_numbers():
    raw = (
        "[instance: b9000564-fe1a-409b-b8cc-1e88b294cd1d] "
        "req-38101a0b-2096-447d-96ea-a692162415ae from 10.11.10.1 "
        "base a489c868f0c37da93b76227c91bb03908ac0e742 took 12.5 s"
    )
    masked = mask_message(raw)
    assert "<*>" in masked
    assert "b9000564" not in masked
    assert "38101a0b" not in masked
    assert "10.11.10.1" not in masked
    assert "a489c868" not in masked
    assert "12.5" not in masked


def test_generate_summary_empty():
    summary = generate_summary([])
    assert isinstance(summary, DatasetSummary)
    assert summary.total_records == 0
    assert summary.time_range is None
    assert summary.top_services == []
    assert summary.top_error_messages == []
    assert summary.distinct_instances == 0
    assert summary.distinct_requests == 0


def test_generate_summary_aggregates_and_masks_errors():
    records = _sample_records()
    summary = generate_summary(records, top_n=5, malformed_lines=2)

    assert summary.total_records == 5
    assert summary.malformed_lines == 2
    assert summary.time_range is not None
    assert summary.time_range.start == records[0].timestamp
    assert summary.time_range.end == records[-1].timestamp
    assert summary.split_counts == {"abnormal": 3, "normal": 2}
    assert summary.level_counts == {"CRITICAL": 1, "ERROR": 2, "INFO": 1, "WARNING": 1}
    assert summary.distinct_instances == 2
    assert summary.distinct_requests == 3

    assert summary.top_services[0].service == "nova-compute"
    assert summary.top_services[0].count == 3
    assert summary.top_services[0].error_count == 2
    assert summary.top_services[0].warning_count == 1

    assert len(summary.top_error_messages) == 2
    top_err = summary.top_error_messages[0]
    assert top_err.count == 2
    assert top_err.level == "ERROR"
    assert top_err.services == ["nova-compute"]
    assert top_err.message == "[instance: <*>] Failed to spawn instance after <*> s"


def test_generate_summary_unmasked_and_validation():
    records = _sample_records()
    summary = generate_summary(records, mask_messages=False)
    assert len(summary.top_error_messages) == 3

    with pytest.raises(ValueError):
        generate_summary(records, top_n=0)
    with pytest.raises(ValueError):
        generate_summary(records, malformed_lines=-1)


def test_summarize_components():
    rows = summarize_components(_sample_records())
    by_comp = {row["component"]: row for row in rows}
    assert by_comp["nova.compute.manager"]["error_count"] == 2
    assert by_comp["nova.compute.manager"]["error_rate"] == 1.0
    assert by_comp["nova.virt.libvirt.imagecache"]["warning_count"] == 1
    assert by_comp["nova.virt.libvirt.imagecache"]["warning_rate"] == 1.0


def test_query_logs_filters():
    records = _sample_records()

    assert len(query_logs(records, service="nova-compute")) == 3
    assert len(query_logs(records, component="nova.compute.manager")) == 2
    assert len(query_logs(records, level="WARN")) == 1
    assert len(query_logs(records, level="ERR")) == 2
    assert len(query_logs(records, keyword="spawn")) == 2
    assert len(query_logs(records, instance_id="b9000564-fe1a-409b-b8cc-1e88b294cd1d")) == 2
    assert len(query_logs(records, request_id="req-38101a0b-2096-447d-96ea-a692162415ae")) == 2
    assert len(query_logs(records, dataset_split="abnormal")) == 3
    assert len(query_logs(records, http_status=200, min_response_time_s=0.2)) == 1
    assert len(query_logs(records, service="nova-compute", limit=2)) == 2
    assert query_logs(records, limit=0) == []

    # Mixed timezone-aware filter against naive ParsedLog timestamps
    window = query_logs(
        records,
        start_time=datetime(2017, 5, 16, 0, 1, 0, tzinfo=timezone.utc),
        end_time=datetime(2017, 5, 16, 0, 1, 30, tzinfo=timezone.utc),
    )
    assert len(window) == 2


def test_summarize_file_and_cli_round_trip(tmp_path, capsys):
    records = _sample_records()
    jsonl_path = tmp_path / "parsed_logs.jsonl"
    out_path = tmp_path / "summary.json"
    write_jsonl(jsonl_path, records)

    assert len(load_parsed_logs(jsonl_path)) == len(records)

    summary = summarize_file(jsonl_path, out_path, top_n=3)
    loaded = read_json(out_path, DatasetSummary)
    assert loaded == summary
    assert "LOGPULSE LOG EXPLORER" in format_summary_report(loaded)

    cli_out = tmp_path / "cli_summary.json"
    exit_code = main(["--input", str(jsonl_path), "--output", str(cli_out), "--top", "5"])
    assert exit_code == 0
    assert read_json(cli_out, DatasetSummary).total_records == 5

    exit_code_q = main(["--input", str(jsonl_path), "--level", "ERROR", "--keyword", "spawn"])
    assert exit_code_q == 0
    captured = capsys.readouterr()
    assert "Found 2 matching record(s)" in captured.out


def test_multiline_errors_use_first_line(tmp_path, capsys):
    tb = (
        "Error during ComputeManager._run_image_cache_manager_pass\n"
        "Traceback (most recent call last):\n"
        '  File "/usr/lib/python2.7/dist-packages/nova/virt/images.py", line 65, in qemu_img_info\n'
        "InvalidDiskInfo: Disk info file is invalid"
    )
    records = [
        ParsedLog(timestamp=datetime(2017, 5, 16, 3, 19, 45), service="nova-compute", level="ERROR",
                  component="oslo_service.periodic_task", message=tb),
        ParsedLog(timestamp=datetime(2017, 5, 16, 16, 30, 35), service="nova-compute", level="ERROR",
                  component="oslo_service.periodic_task", message=tb.replace("line 65", "line 66")),
    ]
    summary = generate_summary(records)
    assert len(summary.top_error_messages) == 1
    assert summary.top_error_messages[0].count == 2
    assert summary.top_error_messages[0].message == "Error during ComputeManager._run_image_cache_manager_pass"

    path = tmp_path / "logs.jsonl"
    write_jsonl(path, records)
    assert main(["--input", str(path), "--level", "ERROR", "--limit", "1"]) == 0
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert "(+3 traceback lines)" in out
