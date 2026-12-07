from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from pydantic import ValidationError

from logpulse.io import write_jsonl
from logpulse.schemas import DatasetSplit, LogLevel, ParsedLog

LINE_RE = re.compile(
    r"^(?P<log_source>\S+)\s+"
    r"(?P<date>\d{4}-\d{2}-\d{2})\s+"
    r"(?P<time>\d{2}:\d{2}:\d{2}\.\d+)\s+"
    r"(?P<pid>\d+)\s+"
    r"(?P<level>[A-Z]+)\s+"
    r"(?P<component>\S+)\s+"
    r"\[(?P<context>[^\]]*)\]\s*"
    r"(?P<message>.*)$"
)
REQ_RE = re.compile(r"\b(req-[a-zA-Z0-9-]+)\b")
INST_RE = re.compile(r"\[instance:\s*([a-zA-Z0-9-]+)\]")
HTTP_REQ_RE = re.compile(
    r'"(?P<method>GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)\s+(?P<path>\S+)\s+HTTP/[0-9.]+"'
)
STATUS_RE = re.compile(r"\bstatus:\s*(\d+)\b")
LEN_RE = re.compile(r"\blen:\s*(\d+)\b")
TIME_RE = re.compile(r"\btime:\s*([0-9]+(?:\.[0-9]+)?)\b")

LEVEL_MAP = {
    "WARN": "WARNING",
    "ERR": "ERROR",
    "FATAL": "CRITICAL",
}


def parse_timestamp(date_str: str, time_str: str) -> datetime:
    return datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M:%S.%f")


def extract_service(log_source: str, component: str) -> str:
    prefix = log_source.split(".log", 1)[0]
    if prefix and prefix != log_source:
        return prefix
    return component.split(".", 1)[0] if component else "unknown"


def normalize_level(raw_level: str) -> LogLevel:
    mapped = LEVEL_MAP.get(raw_level.strip().upper(), raw_level.strip().upper())
    try:
        return LogLevel(mapped)
    except ValueError:
        return LogLevel.INFO


def extract_http_fields(message: str) -> dict:
    req_m = HTTP_REQ_RE.search(message)
    status_m = STATUS_RE.search(message)
    len_m = LEN_RE.search(message)
    time_m = TIME_RE.search(message)

    return {
        "http_method": req_m.group("method") if req_m else None,
        "http_path": req_m.group("path") if req_m else None,
        "http_status": int(status_m.group(1)) if status_m else None,
        "response_len": int(len_m.group(1)) if len_m else None,
        "response_time_s": float(time_m.group(1)) if time_m else None,
    }


def _build_record(
    match: re.Match[str],
    line_no: int,
    source_file: Optional[str],
    dataset_split: Optional[DatasetSplit],
) -> ParsedLog:
    ctx = match.group("context").strip()
    msg = match.group("message").strip()
    req_match = REQ_RE.search(ctx) or REQ_RE.search(msg)
    inst_match = INST_RE.search(msg)
    http_fields = extract_http_fields(msg)

    return ParsedLog(
        timestamp=parse_timestamp(match.group("date"), match.group("time")),
        service=extract_service(match.group("log_source"), match.group("component")),
        level=normalize_level(match.group("level")),
        message=msg,
        component=match.group("component") or None,
        pid=int(match.group("pid")),
        request_id=req_match.group(1) if req_match else None,
        instance_id=inst_match.group(1) if inst_match else None,
        http_method=http_fields["http_method"],
        http_path=http_fields["http_path"],
        http_status=http_fields["http_status"],
        response_len=http_fields["response_len"],
        response_time_s=http_fields["response_time_s"],
        dataset_split=dataset_split,
        source_file=source_file,
        line_no=line_no,
    )


def parse_openstack_lines(
    lines: list[str],
    source_file: Optional[str] = None,
    dataset_split: Optional[DatasetSplit] = None,
) -> tuple[list[ParsedLog], list[dict]]:
    records: list[ParsedLog] = []
    malformed: list[dict] = []
    current_obj: Optional[ParsedLog] = None
    current_line_no: Optional[int] = None

    for idx, raw in enumerate(lines, start=1):
        clean_line = raw.rstrip("\r\n")
        if not clean_line.strip():
            continue

        m = LINE_RE.match(clean_line)
        if m:
            if current_obj is not None:
                records.append(current_obj)

            try:
                current_obj = _build_record(m, idx, source_file, dataset_split)
                current_line_no = idx
            except (ValidationError, ValueError) as exc:
                malformed.append({"line_no": idx, "error": str(exc), "raw_line": clean_line})
                current_obj = None
                current_line_no = None
        else:
            is_continuation = (
                clean_line.startswith((" ", "\t", "Traceback", "File "))
                or "Traceback" in clean_line
                or clean_line.startswith(
                    ("ValueError:", "KeyError:", "TypeError:", "Exception:")
                )
            )
            if current_obj is not None and is_continuation:
                updated_msg = f"{current_obj.message}\n{clean_line}"
                extra_http = extract_http_fields(updated_msg)
                try:
                    current_obj = current_obj.model_copy(
                        update={
                            "message": updated_msg,
                            "http_method": current_obj.http_method or extra_http["http_method"],
                            "http_path": current_obj.http_path or extra_http["http_path"],
                            "http_status": (
                                current_obj.http_status
                                if current_obj.http_status is not None
                                else extra_http["http_status"]
                            ),
                            "response_len": (
                                current_obj.response_len
                                if current_obj.response_len is not None
                                else extra_http["response_len"]
                            ),
                            "response_time_s": (
                                current_obj.response_time_s
                                if current_obj.response_time_s is not None
                                else extra_http["response_time_s"]
                            ),
                        }
                    )
                except ValidationError as exc:
                    malformed.append(
                        {"line_no": current_line_no, "error": str(exc), "raw_line": clean_line}
                    )
            else:
                malformed.append({"line_no": idx, "raw_line": clean_line})

    if current_obj is not None:
        records.append(current_obj)

    return records, malformed


def parse_openstack_file(
    file_path: str | Path,
    dataset_split: Optional[DatasetSplit] = None,
) -> tuple[list[ParsedLog], list[dict]]:
    path_obj = Path(file_path)
    source_name = os.path.basename(path_obj)
    with open(path_obj, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    return parse_openstack_lines(
        lines,
        source_file=source_name,
        dataset_split=dataset_split,
    )


def parse_and_write_jsonl(
    file_path: str | Path,
    output_path: str | Path = "data/processed/parsed_logs.jsonl",
    dataset_split: Optional[DatasetSplit] = None,
) -> tuple[int, list[dict]]:
    records, malformed = parse_openstack_file(file_path, dataset_split=dataset_split)
    written = write_jsonl(output_path, records)
    return written, malformed