"""Parse OpenStack log files into one parsed_logs.jsonl.

    python -m logpulse.parser                      # all data/raw/openstack_*.log
    python -m logpulse.parser data/raw/openstack_abnormal.log --out data/processed/abnormal.jsonl
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Optional

from logpulse.parser.openstack_parser import parse_files_to_jsonl

DEFAULT_GLOB = "data/raw/openstack_*.log"


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m logpulse.parser", description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*", help=f"log files (default: {DEFAULT_GLOB})")
    ap.add_argument("--out", default="data/processed/parsed_logs.jsonl")
    ap.add_argument(
        "--report",
        default="data/processed/parse_report.json",
        help="per-file counts + malformed lines, as JSON (the explorer's malformed count comes from here)",
    )
    args = ap.parse_args(argv)

    paths = [Path(p) for p in args.paths] or sorted(Path().glob(DEFAULT_GLOB))
    if not paths:
        ap.error(f"no input files given and none match {DEFAULT_GLOB}")
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        ap.error(f"not found: {', '.join(missing)}")

    written, malformed, stats = parse_files_to_jsonl(paths, args.out)

    report = {
        "output": str(args.out),
        "records": written,
        "malformed": len(malformed),
        "files": stats,
        "malformed_lines": malformed[:200],
    }
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    by_split = Counter()
    for s in stats.values():
        by_split[s["dataset_split"] or "unknown"] += s["records"]
    print(f"Parsed {len(paths)} file(s) -> {args.out}")
    for name, s in stats.items():
        print(f"  {name:28} {s['dataset_split'] or '-':9} {s['records']:>8} records  {s['malformed']:>4} malformed  {s['start']} -> {s['end']}")
    print(f"  total {written} records, by split {dict(by_split)}, {len(malformed)} malformed")
    for item in malformed[:3]:
        print(f"    malformed {item.get('source_file')}:{item.get('line_no')}: {item.get('raw_line', '')[:120]}")
    print(f"Report: {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
