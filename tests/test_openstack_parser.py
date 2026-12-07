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

# --- multi-file output, split inference, unknown levels, prefixed tracebacks ---

from logpulse.parser import infer_dataset_split, parse_files_to_jsonl  # noqa: E402

_PFX = "nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 03:19:45.356 2931 ERROR oslo_service.periodic_task"


def _line(ts: str, level: str = "INFO", msg: str = "Claim successful") -> str:
    return (
        f"nova-compute.log.1.2017-05-16_13:53:08 2017-05-16 {ts} 2931 {level} "
        f"nova.compute.manager [req-abc - - - - -] {msg}\n"
    )


def test_prefixed_traceback_lines_fold_into_previous_record():
    lines = [
        f"{_PFX} [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Error during ComputeManager._run_image_cache_manager_pass",
        f"{_PFX} Traceback (most recent call last):",
        f'{_PFX}   File "/usr/lib/python2.7/dist-packages/oslo_service/periodic_task.py", line 220, in run_periodic_tasks',
        f"{_PFX}     task(self, context)",
        f"{_PFX} InvalidDiskInfo: Disk info file is invalid",
    ]
    records, malformed = parse_openstack_lines(lines)
    assert malformed == []
    assert len(records) == 1
    msg = records[0].message
    assert msg.startswith("Error during ComputeManager")
    assert '  File "/usr/lib/python2.7' in msg  # indentation kept
    assert msg.endswith("InvalidDiskInfo: Disk info file is invalid")
    assert records[0].level == "ERROR"


def test_prefixed_line_from_another_process_is_its_own_record():
    other = _PFX.replace(" 2931 ", " 4000 ")
    lines = [f"{_PFX} [req-1 - - - - -] first", f"{other} standalone message"]
    records, malformed = parse_openstack_lines(lines)
    assert malformed == []
    assert [r.message for r in records] == ["first", "standalone message"]
    assert records[1].request_id is None


def test_known_level_aliases_and_unknown_levels():
    records, malformed = parse_openstack_lines(
        [_line("00:00:01.000", "AUDIT"), _line("00:00:02.000", "BOGUS")]
    )
    assert [r.level for r in records] == ["INFO"]
    assert len(malformed) == 1
    assert "unknown log level" in malformed[0]["error"]


@pytest.mark.parametrize(
    "name,expected",
    [
        ("openstack_abnormal.log", DatasetSplit.ABNORMAL),
        ("data/raw/openstack_normal2.log", DatasetSplit.NORMAL),
        ("other.log", None),
    ],
)
def test_infer_dataset_split(name, expected):
    assert infer_dataset_split(name) == expected


def test_parse_files_to_jsonl_combines_and_sorts(tmp_path):
    normal = tmp_path / "openstack_normal1.log"
    abnormal = tmp_path / "openstack_abnormal.log"
    # out of time order on purpose: raw files interleave service logs
    normal.write_text(_line("00:00:05.000") + _line("00:00:01.000"), encoding="utf-8")
    abnormal.write_text(_line("00:00:03.000", "WARNING") + "garbage line\n", encoding="utf-8")

    out = tmp_path / "parsed_logs.jsonl"
    written, malformed, stats = parse_files_to_jsonl([normal, abnormal], out)

    loaded = list(read_jsonl(out, ParsedLog))
    assert written == len(loaded) == 3
    assert [r.dataset_split for r in loaded] == ["normal", "normal", "abnormal"]
    assert loaded[0].timestamp < loaded[1].timestamp
    assert malformed == [{"line_no": 2, "raw_line": "garbage line", "source_file": "openstack_abnormal.log"}]
    assert stats["openstack_normal1.log"]["records"] == 2
    assert stats["openstack_abnormal.log"]["dataset_split"] == "abnormal"


def test_parser_cli_writes_output_and_report(tmp_path):
    import json

    from logpulse.parser.__main__ import main

    src = tmp_path / "openstack_normal1.log"
    src.write_text(_line("00:00:01.000"), encoding="utf-8")
    out, report = tmp_path / "out.jsonl", tmp_path / "report.json"
    assert main([str(src), "--out", str(out), "--report", str(report)]) == 0
    assert len(list(read_jsonl(out, ParsedLog))) == 1
    assert json.loads(report.read_text(encoding="utf-8"))["records"] == 1
