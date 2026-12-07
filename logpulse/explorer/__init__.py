"""Module 1C (Rahul): log explorer and summary stats.

In:  ParsedLog records (tests/fixtures/sample_parsed_logs.jsonl first, then data/processed/parsed_logs.jsonl)
Out: data/processed/summary.json  (DatasetSummary, see logpulse.schemas)

Branch: feat/log-summary
"""

from logpulse.explorer.explorer import (
    format_summary_report,
    generate_summary,
    headline,
    load_parsed_logs,
    main,
    mask_message,
    query_logs,
    summarize_components,
    summarize_file,
)

__all__ = [
    "format_summary_report",
    "generate_summary",
    "headline",
    "load_parsed_logs",
    "main",
    "mask_message",
    "query_logs",
    "summarize_components",
    "summarize_file",
]
