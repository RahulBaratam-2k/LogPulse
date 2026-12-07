"""
tests/test_day1.py
Member 5 (Shreya) - Module 1E, Task 2

NOTE: tests/test_schemas.py (Joshith, PR #1) already proves the Pydantic
models themselves reject bad data. This file does NOT repeat that. It
answers three different questions:

  1. Fixture sanity  - do the checked-in tests/fixtures/*.json(l) files
                        actually exist, load, and agree with each other
                        (e.g. does summary.total_records == len(parsed_logs))?
  2. Edge cases       - do blank/corrupted lines, multi-line stack traces,
                        and empty time windows get handled without crashing,
                        ahead of Abijeeth's (1B) real parser landing?
  3. Sanity check     - once real normal/abnormal parser output + Joshith's
                        (1A) real anomaly engine exist, does the abnormal
                        slice actually show more anomalies than the normal
                        slice? (stubbed until then)

Run with:
    pytest tests/test_day1.py -v
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from logpulse.schemas import DatasetSummary, EarlyAnomaly, MetricPoint, ParsedLog

FIXTURES = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Pytest fixtures (not to be confused with our JSON fixture files)
# ---------------------------------------------------------------------------

@pytest.fixture
def parsed_logs() -> list[ParsedLog]:
    path = FIXTURES / "sample_parsed_logs.jsonl"
    with open(path, encoding="utf-8") as f:
        return [ParsedLog.model_validate_json(line) for line in f if line.strip()]


@pytest.fixture
def summary() -> DatasetSummary:
    path = FIXTURES / "sample_summary.json"
    return DatasetSummary.model_validate_json(path.read_text(encoding="utf-8"))


@pytest.fixture
def anomalies() -> list[EarlyAnomaly]:
    path = FIXTURES / "sample_anomalies.json"
    return [EarlyAnomaly.model_validate(a) for a in json.loads(path.read_text(encoding="utf-8"))]


@pytest.fixture
def metrics() -> list[MetricPoint]:
    path = FIXTURES / "sample_metrics.json"
    return [MetricPoint.model_validate(m) for m in json.loads(path.read_text(encoding="utf-8"))]


# ---------------------------------------------------------------------------
# 1. Fixture sanity - files exist, load, and agree with each other
# ---------------------------------------------------------------------------

def test_all_fixture_files_exist():
    for name in (
        "sample_parsed_logs.jsonl",
        "sample_summary.json",
        "sample_anomalies.json",
        "sample_metrics.json",
    ):
        path = FIXTURES / name
        assert path.exists(), f"missing fixture: {name} - run scripts/make_fixtures.py"
        assert path.stat().st_size > 0, f"fixture {name} is empty"


def test_parsed_logs_fixture_not_empty(parsed_logs):
    assert len(parsed_logs) > 0, "fixture file is empty - did make_fixtures.py run?"


def test_summary_total_matches_parsed_log_count(parsed_logs, summary):
    assert summary.total_records == len(parsed_logs), (
        "DatasetSummary.total_records disagrees with the actual number of "
        "ParsedLog records in sample_parsed_logs.jsonl - fixtures are out of sync, "
        "re-run scripts/make_fixtures.py"
    )


def test_summary_level_counts_match_parsed_logs(parsed_logs, summary):
    from collections import Counter

    actual = Counter(r.level for r in parsed_logs)
    for level, count in summary.level_counts.items():
        assert actual.get(level, 0) == count, (
            f"summary says {count} {level} records but fixture has {actual.get(level, 0)}"
        )


def test_summary_time_range_matches_parsed_logs(parsed_logs, summary):
    assert summary.time_range is not None
    timestamps = sorted(r.timestamp for r in parsed_logs)
    assert summary.time_range.start == timestamps[0]
    assert summary.time_range.end == timestamps[-1]


def test_anomaly_evidence_lines_exist_in_parsed_logs(parsed_logs, anomalies):
    """Every anomaly's evidence should be traceable back to a real log line,
    not invented out of thin air (keeps us honest for the checkpoint demo)."""
    parsed_messages = {(r.timestamp, r.message) for r in parsed_logs}
    for anomaly in anomalies:
        for ev in anomaly.evidence:
            assert (ev.timestamp, ev.message) in parsed_messages, (
                f"anomaly {anomaly.anomaly_id} cites evidence not found in "
                "sample_parsed_logs.jsonl - evidence must be real log lines"
            )


def test_metrics_cover_the_summary_time_range(summary, metrics):
    assert len(metrics) > 0, "no MetricPoint buckets produced"
    bucket_starts = sorted(m.window_start for m in metrics)
    assert bucket_starts[0] <= summary.time_range.start


# ---------------------------------------------------------------------------
# 2. Edge cases - what Abijeeth's (1B) real parser must survive
# ---------------------------------------------------------------------------
from logpulse.parser import parse_openstack_lines


def test_blank_lines_do_not_crash():
    records, malformed = parse_openstack_lines([""])
    assert records == []
    assert malformed == []


def test_whitespace_only_lines_do_not_crash():
    records, malformed = parse_openstack_lines(["   \t  "])
    assert records == []
    assert malformed == []


def test_corrupted_short_line_does_not_crash():
    records, malformed = parse_openstack_lines(["garbage ???"])
    assert records == []
    assert len(malformed) == 1
    assert malformed[0]["raw_line"] == "garbage ???"


def test_multiline_stack_trace_is_handled():
    """A Python/Java-style stack trace spans several physical lines. The real
    parser folds the indented continuation lines into the triggering ERROR
    record's message (see docs/milestone1_exploration.md: multi-line
    tracebacks are "folded into one record each"). A line that no longer
    looks like an indented continuation (the final summary line here) is
    not folded in. Either way, none of this should raise."""
    stack_trace_block = [
        "nova-compute.log 2017-05-16 00:00:04.500 2931 ERROR nova.compute.manager "
        "Traceback (most recent call last):",
        '  File "manager.py", line 123, in _do_build_and_run_instance',
        "    raise exception.BuildAbortException(...)",
        "nova.exception.BuildAbortException: Build of instance aborted",
    ]
    records, malformed = parse_openstack_lines(stack_trace_block)  # should not raise
    assert len(records) == 1
    assert records[0].level == "ERROR"
    assert "Traceback (most recent call last):" in records[0].message
    assert len(malformed) == 1


def test_empty_time_window_produces_zero_not_crash():
    def compute_window_error_rate(records_in_window):
        if not records_in_window:
            return 0.0
        return sum(1 for r in records_in_window if r.get("level") == "ERROR") / len(
            records_in_window
        )

    assert compute_window_error_rate([]) == 0.0


# ---------------------------------------------------------------------------
# 3. Normal vs. Abnormal sanity check
# ---------------------------------------------------------------------------

def test_abnormal_slice_has_more_anomalies_than_normal_slice():
    """
    STUB until Abijeeth (1B) ships real parsed openstack_normal /
    openstack_abnormal output and Joshith (1A) ships the real anomaly
    engine. Wire this up then:

        normal_anomalies = anomaly_engine.run(parsed_normal_logs)
        abnormal_anomalies = anomaly_engine.run(parsed_abnormal_logs)
        assert len(abnormal_anomalies) > len(normal_anomalies)

    This is the actual sanity check the Day 1 checkpoint needs: the
    pipeline must flag the known-bad slice as worse than the known-good one.
    """
    pytest.skip(
        "stub until Module 1B's real normal/abnormal parsed output and "
        "Module 1A's anomaly engine are both merged - wire this up then"
    )