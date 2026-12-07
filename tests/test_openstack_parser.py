import pytest

from logpulse.io import read_jsonl, write_jsonl
from logpulse.parser import extract_http_fields, parse_openstack_lines
from logpulse.schemas import DatasetSplit, ParsedLog


def test_standard_http_line_and_fields():
    line = (
        "nova-api.log.1.2017-05-16_13:53:08 2017-05-16 00:00:00.008 25746 INFO "
        "nova.osapi_compute.wsgi.server "
        "[req-38101a0b-2096-447d-96ea-a692162415ae 113d3a99c3da401fbd62cc2caa5b96d2 "
        "54fadb412c4e40cdbaed9335e4c35a9e - - -] "
        '10.11.10.1 "GET /v2/54fadb412c4e40cdbaed9335e4c35a9e/servers/detail HTTP/1.1" '
        "status: 200 len: 1893 time: 0.2477829"
    )
    records, malformed = parse_openstack_lines(
        [line], source_file="test.log", dataset_split=DatasetSplit.NORMAL
    )
    assert malformed == []
    assert len(records) == 1
    rec = records[0]
    assert isinstance(rec, ParsedLog)
    assert rec.service == "nova-api"
    assert rec.level == "INFO"
    assert rec.pid == 25746
    assert rec.request_id == "req-38101a0b-2096-447d-96ea-a692162415ae"
    assert rec.http_method == "GET"
    assert rec.http_path == "/v2/54fadb412c4e40cdbaed9335e4c35a9e/servers/detail"
    assert rec.http_status == 200
    assert rec.response_len == 1893
    assert rec.response_time_s == pytest.approx(0.2477829)
    assert rec.dataset_split == "normal"
    assert rec.line_no == 1


def test_instance_id_extraction():
    line = (
        "nova-compute.log.1.2017-05-16_13:53:08 2017-05-16 00:02:10.120 2931 INFO "
        "nova.compute.manager [req-abc123 - - - - -] "
        "[instance: b9000564-fe1a-409b-b8cc-1e88b294cd1d] Claim successful"
    )
    records, malformed = parse_openstack_lines(
        [line], dataset_split=DatasetSplit.ABNORMAL
    )
    assert malformed == []
    assert records[0].instance_id == "b9000564-fe1a-409b-b8cc-1e88b294cd1d"
    assert records[0].service == "nova-compute"
    assert records[0].dataset_split == "abnormal"


def test_multiline_traceback_appended_to_previous_record():
    lines = [
        "nova-compute.log.1.2017-05-16_13:53:08 2017-05-16 00:05:00.001 2931 ERROR "
        "nova.compute.manager [-] Error during instance launch",
        "Traceback (most recent call last):",
        '  File "/usr/lib/python2.7/nova/compute/manager.py", line 100, in run',
        "    raise RuntimeError('boom')",
    ]
    records, malformed = parse_openstack_lines(lines)
    assert malformed == []
    assert len(records) == 1
    assert "Traceback (most recent call last):" in records[0].message
    assert "RuntimeError('boom')" in records[0].message


def test_malformed_lines_are_captured():
    lines = [
        "corrupted line with no timestamp or structure",
        "another broken entry 12345",
    ]
    records, malformed = parse_openstack_lines(lines)
    assert len(records) == 0
    assert len(malformed) == 2


def test_extract_http_fields_non_http_message():
    assert extract_http_fields("Instance spawned successfully") == {
        "http_method": None,
        "http_path": None,
        "http_status": None,
        "response_len": None,
        "response_time_s": None,
    }


def test_jsonl_roundtrip_with_io_helpers(tmp_path):
    line = (
        "nova-api.log.1.2017-05-16_13:53:08 2017-05-16 00:00:00.008 25746 INFO "
        "nova.osapi_compute.wsgi.server [req-111 - - - - -] "
        '10.11.10.1 "GET /v2/servers HTTP/1.1" status: 200 len: 100 time: 0.1'
    )
    records, _ = parse_openstack_lines([line])
    out_file = tmp_path / "out.jsonl"
    written = write_jsonl(out_file, records)
    assert written == 1
    loaded = list(read_jsonl(out_file, ParsedLog))
    assert len(loaded) == 1
    assert loaded[0].request_id == "req-111"