"""python -m logpulse.run: the whole Day 1 pipeline in one command.

    raw logs --parser--> parsed_logs.jsonl --explorer--> summary.json
                                           --early_warning--> anomalies.json, metrics.json, evaluation.json
             (--analyst) --Claude--> docs/milestone2_findings.md
             --dashboard--> data/processed/dashboard.html (+ docs/dashboard.html with --publish)

Use --skip-parse to reuse an existing parsed_logs.jsonl.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Optional

from logpulse.dashboard import main as dashboard_main
from logpulse.early_warning.__main__ import main as early_warning_main
from logpulse.explorer import main as explorer_main
from logpulse.parser.__main__ import main as parser_main

PROCESSED = Path("data/processed")


def _step(title: str) -> float:
    print(f"\n=== {title} " + "=" * max(0, 60 - len(title)), flush=True)
    return time.perf_counter()


def _done(s: float) -> None:
    print(f"({time.perf_counter() - s:.1f}s)")


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m logpulse.run", description="Run the LogPulse Day 1 pipeline")
    ap.add_argument("--skip-parse", action="store_true", help="reuse data/processed/parsed_logs.jsonl")
    ap.add_argument("--analyst", action="store_true", help="also run the Claude analyst (needs the [agent] extra)")
    ap.add_argument("--publish", action="store_true", help="also write docs/dashboard.html (the committed demo copy)")
    a = ap.parse_args(argv)

    t = time.perf_counter()
    if not a.skip_parse:
        s = _step("1/4 parse raw logs (1B)")
        parser_main([])
        _done(s)

    s = _step("2/4 explore + summary (1C)")
    report = PROCESSED / "parse_report.json"
    malformed = json.loads(report.read_text(encoding="utf-8")).get("malformed", 0) if report.exists() else 0
    explorer_main(["--malformed", str(malformed)])
    _done(s)

    s = _step("3/4 early-warning engine (1A)")
    early_warning_main([])
    _done(s)

    if a.analyst:
        s = _step("+ Claude analyst")
        try:
            from logpulse.agents.analyst import main as analyst_main
            analyst_main([])
        except (Exception, SystemExit) as e:  # optional step: never block the dashboard
            print(f"Claude analyst skipped: {e}\n"
                  "The dashboard uses the committed docs/milestone2_findings.md instead.", flush=True)
        _done(s)

    s = _step("4/4 dashboard")
    dashboard_main([])
    if a.publish:
        dashboard_main(["--out", "docs/dashboard.html"])
    _done(s)

    print(f"\nDone in {time.perf_counter() - t:.1f}s. Open {PROCESSED / 'dashboard.html'} in a browser.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
