"""Core exploration, querying, and DatasetSummary generation for Module 1C."""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

from logpulse.io import read_jsonl, write_json
from logpulse.schemas import (
    DatasetSplit,
    DatasetSummary,
    LogLevel,
    MessageStat,
    ParsedLog,
    ServiceStat,
    TimeRange,
)

ERROR_LEVELS = {LogLevel.ERROR.value, LogLevel.CRITICAL.value}

_REQ_RE = re.compile(r"\breq-[0-9a-fA-F-]+\b")
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_IP_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_HEX_RE = re.compile(r"\b[0-9a-fA-F]{16,}\b")
_NUM_RE = re.compile(r"\b\d+(?:\.\d+)?\b")


def _as_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes to UTC so comparisons never raise TypeError."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def mask_message(message: str) -> str:
    """Mask variable IDs, IPs, hex hashes, and numbers for recurring error grouping."""
    text = " ".join(message.split())
    text = _REQ_RE.sub("req-<*>", text)
    text = _UUID_RE.sub("<*>", text)
    text = _IP_RE.sub("<*>", text)
    text = _HEX_RE.sub("<*>", text)
    text = _NUM_RE.sub("<*>", text)
    return text


def headline(message: str) -> str:
    """First line of a message. Tracebacks are folded into one record by the
    parser, so the first line is the error itself and the rest is the stack."""
    return message.strip().splitlines()[0].strip() if message.strip() else ""


def load_parsed_logs(path: str | Path) -> list[ParsedLog]:
    """Load validated ParsedLog records from a JSONL file."""
    return list(read_jsonl(path, ParsedLog))


def generate_summary(
    records: Iterable[ParsedLog],
    *,
    top_n: int = 10,
    malformed_lines: int = 0,
    mask_messages: bool = True,
    generated_at: Optional[datetime] = None,
) -> DatasetSummary:
    """Build a DatasetSummary matching logpulse.schemas from ParsedLog records."""
    if top_n < 1:
        raise ValueError("top_n must be at least 1")
    if malformed_lines < 0:
        raise ValueError("malformed_lines cannot be negative")

    total_records = 0
    min_ts: Optional[datetime] = None
    max_ts: Optional[datetime] = None

    split_counts: Counter[str] = Counter()
    level_counts: Counter[str] = Counter()

    service_totals: Counter[str] = Counter()
    service_errors: Counter[str] = Counter()
    service_warnings: Counter[str] = Counter()

    error_msg_counts: Counter[str] = Counter()
    error_msg_levels: dict[str, Counter[str]] = defaultdict(Counter)
    error_msg_services: dict[str, set[str]] = defaultdict(set)

    distinct_instances: set[str] = set()
    distinct_requests: set[str] = set()

    for rec in records:
        total_records += 1

        if min_ts is None or _as_utc(rec.timestamp) < _as_utc(min_ts):
            min_ts = rec.timestamp
        if max_ts is None or _as_utc(rec.timestamp) > _as_utc(max_ts):
            max_ts = rec.timestamp

        if rec.dataset_split is not None:
            split_counts[str(rec.dataset_split)] += 1

        level_val = str(rec.level)
        level_counts[level_val] += 1

        service_totals[rec.service] += 1
        if level_val in ERROR_LEVELS:
            service_errors[rec.service] += 1
        elif level_val == LogLevel.WARNING.value:
            service_warnings[rec.service] += 1

        if rec.instance_id:
            distinct_instances.add(rec.instance_id)
        if rec.request_id:
            distinct_requests.add(rec.request_id)

        if level_val in ERROR_LEVELS and rec.message.strip():
            first = headline(rec.message)
            key = mask_message(first) if mask_messages else first
            error_msg_counts[key] += 1
            error_msg_levels[key][level_val] += 1
            error_msg_services[key].add(rec.service)

    time_range = (
        TimeRange(start=min_ts, end=max_ts)
        if min_ts is not None and max_ts is not None
        else None
    )

    sorted_services = sorted(
        service_totals.items(),
        key=lambda item: (-item[1], item[0]),
    )[:top_n]
    top_services = [
        ServiceStat(
            service=svc,
            count=count,
            error_count=service_errors[svc],
            warning_count=service_warnings[svc],
        )
        for svc, count in sorted_services
    ]

    sorted_errors = sorted(
        error_msg_counts.items(),
        key=lambda item: (-item[1], item[0]),
    )[:top_n]
    top_error_messages = [
        MessageStat(
            message=msg,
            count=count,
            level=LogLevel(
                sorted(
                    error_msg_levels[msg].items(),
                    key=lambda lvl: (-lvl[1], lvl[0]),
                )[0][0]
            ),
            services=sorted(error_msg_services[msg]),
        )
        for msg, count in sorted_errors
    ]

    return DatasetSummary(
        generated_at=generated_at or datetime.now(timezone.utc),
        total_records=total_records,
        malformed_lines=malformed_lines,
        time_range=time_range,
        split_counts=dict(sorted(split_counts.items())),
        level_counts=dict(sorted(level_counts.items())),
        top_services=top_services,
        top_error_messages=top_error_messages,
        distinct_instances=len(distinct_instances),
        distinct_requests=len(distinct_requests),
    )


def summarize_components(records: Iterable[ParsedLog]) -> list[dict]:
    """Compute per-component severity counts and error/warning rates for exploration."""
    totals: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    warnings: Counter[str] = Counter()

    for rec in records:
        comp = rec.component or rec.service
        totals[comp] += 1
        lvl = str(rec.level)
        if lvl in ERROR_LEVELS:
            errors[comp] += 1
        elif lvl == LogLevel.WARNING.value:
            warnings[comp] += 1

    rows = []
    for comp, total in totals.items():
        err = errors[comp]
        warn = warnings[comp]
        rows.append(
            {
                "component": comp,
                "total": total,
                "error_count": err,
                "warning_count": warn,
                "error_rate": round(err / total, 6),
                "warning_rate": round(warn / total, 6),
                "issue_rate": round((err + warn) / total, 6),
            }
        )

    rows.sort(
        key=lambda r: (-r["error_rate"], -r["issue_rate"], -r["total"], r["component"])
    )
    return rows


def query_logs(
    records: Iterable[ParsedLog],
    *,
    service: Optional[str] = None,
    component: Optional[str] = None,
    level: Optional[LogLevel | str] = None,
    keyword: Optional[str] = None,
    instance_id: Optional[str] = None,
    request_id: Optional[str] = None,
    dataset_split: Optional[DatasetSplit | str] = None,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    http_status: Optional[int] = None,
    min_response_time_s: Optional[float] = None,
    limit: Optional[int] = None,
) -> list[ParsedLog]:
    """Filter ParsedLog records by service, component, level, keyword, IDs, HTTP, or time window."""
    if limit is not None and limit < 0:
        raise ValueError("limit cannot be negative")
    if limit == 0:
        return []

    target_service = service.strip().lower() if service else None
    target_component = component.strip().lower() if component else None
    target_level = str(level).strip().upper() if level else None
    if target_level == "WARN":
        target_level = "WARNING"
    elif target_level == "ERR":
        target_level = "ERROR"
    target_keyword = keyword.lower() if keyword else None
    target_instance = instance_id.strip().lower() if instance_id else None
    target_request = request_id.strip().lower() if request_id else None
    target_split = str(dataset_split).strip().lower() if dataset_split else None
    start_utc = _as_utc(start_time) if start_time else None
    end_utc = _as_utc(end_time) if end_time else None

    matches: list[ParsedLog] = []
    for rec in records:
        if target_service and rec.service.lower() != target_service:
            continue
        if target_component and (rec.component or "").lower() != target_component:
            continue
        if target_level and str(rec.level).upper() != target_level:
            continue
        if target_keyword and target_keyword not in rec.message.lower():
            continue
        if target_instance and (rec.instance_id or "").lower() != target_instance:
            continue
        if target_request and (rec.request_id or "").lower() != target_request:
            continue
        if target_split and (str(rec.dataset_split or "")).lower() != target_split:
            continue
        if start_utc and _as_utc(rec.timestamp) < start_utc:
            continue
        if end_utc and _as_utc(rec.timestamp) > end_utc:
            continue
        if http_status is not None and rec.http_status != http_status:
            continue
        if (
            min_response_time_s is not None
            and (rec.response_time_s is None or rec.response_time_s < min_response_time_s)
        ):
            continue

        matches.append(rec)
        if limit is not None and len(matches) >= limit:
            break

    return matches


def summarize_file(
    input_path: str | Path = "data/processed/parsed_logs.jsonl",
    output_path: str | Path = "data/processed/summary.json",
    *,
    top_n: int = 10,
    malformed_lines: int = 0,
    mask_messages: bool = True,
) -> DatasetSummary:
    """Read ParsedLog JSONL from input_path and write DatasetSummary JSON to output_path."""
    records = read_jsonl(input_path, ParsedLog)
    summary = generate_summary(
        records,
        top_n=top_n,
        malformed_lines=malformed_lines,
        mask_messages=mask_messages,
    )
    write_json(output_path, summary)
    return summary


def format_summary_report(summary: DatasetSummary) -> str:
    """Render a readable CLI report of a DatasetSummary."""
    lines = [
        "========== LOGPULSE LOG EXPLORER ==========",
        f"Total Records:       {summary.total_records}",
        f"Malformed Lines:     {summary.malformed_lines}",
        f"Distinct Instances:  {summary.distinct_instances}",
        f"Distinct Requests:   {summary.distinct_requests}",
        f"Split Counts:        {summary.split_counts}",
        f"Level Counts:        {summary.level_counts}",
    ]
    if summary.time_range:
        lines.append(
            f"Time Range:          {summary.time_range.start.isoformat()} -> {summary.time_range.end.isoformat()}"
        )
    else:
        lines.append("Time Range:          None")

    lines.append("\nTop Services:")
    if summary.top_services:
        for svc in summary.top_services:
            lines.append(
                f"  - {svc.service}: total={svc.count}, errors={svc.error_count}, warnings={svc.warning_count}"
            )
    else:
        lines.append("  (none)")

    lines.append("\nTop Error Messages:")
    if summary.top_error_messages:
        for err in summary.top_error_messages:
            svcs = ", ".join(err.services)
            lines.append(f"  - [{err.level}] ({err.count}x, {svcs}) {err.message}")
    else:
        lines.append("  (none)")

    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m logpulse.explorer",
        description="LogPulse Module 1C: Log Explorer & DatasetSummary Generator",
    )
    parser.add_argument(
        "--input",
        default="data/processed/parsed_logs.jsonl",
        help="Path to parsed_logs.jsonl (default: data/processed/parsed_logs.jsonl)",
    )
    parser.add_argument(
        "--output",
        default="data/processed/summary.json",
        help="Output path for summary.json (default: data/processed/summary.json)",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=10,
        help="Maximum number of top services and error messages (default: 10)",
    )
    parser.add_argument(
        "--malformed",
        type=int,
        default=0,
        help="Number of malformed raw lines reported by parser (default: 0)",
    )
    parser.add_argument(
        "--no-mask",
        action="store_true",
        help="Do not mask IDs/numbers when grouping top error messages",
    )

    # Optional log query mode
    parser.add_argument("--query", action="store_true", help="Print matching log lines instead of generating summary")
    parser.add_argument("--service", default=None, help="Filter by service name")
    parser.add_argument("--component", default=None, help="Filter by component logger")
    parser.add_argument("--level", default=None, help="Filter by log level")
    parser.add_argument("--keyword", default=None, help="Filter by substring in message")
    parser.add_argument("--instance-id", default=None, help="Filter by VM instance UUID")
    parser.add_argument("--request-id", default=None, help="Filter by request ID")
    parser.add_argument("--split", default=None, help="Filter by dataset_split (normal/abnormal)")
    parser.add_argument("--limit", type=int, default=20, help="Max query results to display (default: 20)")

    args = parser.parse_args(argv)
    if args.top < 1:
        parser.error("--top must be at least 1")

    query_filters_used = any(
        [
            args.query,
            args.service,
            args.component,
            args.level,
            args.keyword,
            args.instance_id,
            args.request_id,
            args.split,
        ]
    )

    if query_filters_used:
        matches = query_logs(
            read_jsonl(args.input, ParsedLog),
            service=args.service,
            component=args.component,
            level=args.level,
            keyword=args.keyword,
            instance_id=args.instance_id,
            request_id=args.request_id,
            dataset_split=args.split,
            limit=args.limit,
        )
        print(f"Found {len(matches)} matching record(s) (limit={args.limit}):")
        for rec in matches:
            extra = len(rec.message.strip().splitlines()) - 1
            print(
                f"{rec.timestamp.isoformat()} [{rec.level}] {rec.service}"
                + (f" ({rec.component})" if rec.component else "")
                + f": {headline(rec.message)}"
                + (f"  (+{extra} traceback lines)" if extra > 0 else "")
            )
        return 0

    summary = summarize_file(
        args.input,
        args.output,
        top_n=args.top,
        malformed_lines=args.malformed,
        mask_messages=not args.no_mask,
    )
    print(format_summary_report(summary))
    print(f"\nSummary saved to: {args.output}")
    return 0
