"""Claude analyst on top of the early-warning engine: turns alerts into findings a person can act on.

The engine (``logpulse.early_warning``) does the detection and every number. This step asks
Claude, through the Claude Agent SDK, to read those outputs, check the evidence lines in the
raw logs itself (read-only tools: Read, Grep, Glob), and write the findings as Markdown.
Python writes the file; the agent cannot change anything.

Needs ``pip install -e ".[agent]"`` and a signed-in Claude Code on this machine
(the SDK runs the local ``claude`` CLI and reuses its login). CI never runs this.

    python -m logpulse.agents.analyst            # -> docs/milestone2_findings.md
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "claude-opus-5-5"

SYSTEM_PROMPT = """You are the Log Analysis Agent of LogPulse, a reliability tool for an OpenStack (nova) cloud.
A statistical engine has already scanned the logs and written its alerts. Your job is to explain them to an
on-call engineer and to a hackathon judge: what happened, which alerts are real risks, which are expected
noise, and which signals give early warning.

Ground rules:
- Every number you write must come from the files you read (anomalies.json, evaluation.json, baseline.json,
  summary.json) or from log lines you looked at. Never estimate or invent figures.
- Cite alerts by their anomaly_id, and cite log lines as `<file>:<line>` (data/raw/<source_file>, line_no).
- Before you finish, open the evidence for at least the three most important alerts in the raw logs with
  Grep (use line numbers) and confirm the lines say what the alert claims. Say what you checked.
- There is no CPU or memory data in this dataset. Do not discuss CPU or memory.
- Be concise and concrete. Plain English, short sentences, no marketing language."""

TASK = """Read these files in data/processed/: anomalies.json (the alerts), evaluation.json (checks against
loghub's anomaly labels, false alarms on held-out normal data, precursors of CRITICAL errors), baseline.json
(what normal looks like, learned on openstack_normal1.log) and summary.json. Raw logs are in data/raw/.

Then write the Milestone 2 findings as Markdown with exactly these sections:

## Headline
Three to five bullets a judge can read in 30 seconds.

## Top risks
A table: rank, anomaly_id, what happened, severity, evidence (`file:line`), real risk or expected noise.
At most 8 rows, most important first.

## Normal spike or real anomaly?
Which alerts are expected or recurring (tags recurring / recurring_daily) and why, and which are real.

## Early warning signals
What could be seen before each failure, and how much earlier (lead_time_s, precursor alerts).
Be honest about weak signals.

## What I checked
The log lines you opened to confirm alerts, and anything that did not match.

## Hand-off to Day 2
Hypotheses for the Correlation and Prediction agents: which alerts are probably linked, and what to predict next.

Output only the Markdown document, starting at the first heading."""


async def _ask(model: str, max_turns: int) -> tuple[str, dict]:
    from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        model=model,
        cwd=str(ROOT),
        allowed_tools=["Read", "Grep", "Glob"],
        disallowed_tools=["Write", "Edit", "NotebookEdit", "Bash", "WebFetch", "WebSearch", "Task", "Agent"],
        permission_mode="dontAsk",
        max_turns=max_turns,
        setting_sources=[],          # don't load the user's own CLAUDE.md or settings
        env={"CLAUDECODE": ""},      # allow running from inside a Claude Code session
    )
    result, meta = "", {}
    async for message in query(prompt=TASK, options=options):
        if isinstance(message, ResultMessage):
            if message.is_error or not message.result:
                raise RuntimeError(f"analyst failed: {message.subtype} {getattr(message, 'errors', '')}")
            result = message.result
            meta = {"turns": message.num_turns, "duration_s": round((message.duration_ms or 0) / 1000),
                    "cost_usd_estimate": message.total_cost_usd}
    return result, meta


def run(out: Path, model: str = DEFAULT_MODEL, max_turns: int = 40) -> Path:
    processed = ROOT / "data" / "processed"
    for name in ("anomalies.json", "evaluation.json", "baseline.json"):
        if not (processed / name).exists():
            raise SystemExit(f"missing data/processed/{name}: run `python -m logpulse.early_warning` first")
    try:
        import claude_agent_sdk  # noqa: F401
    except ImportError:
        raise SystemExit('claude-agent-sdk is not installed: pip install -e ".[agent]"')

    text, meta = asyncio.run(_ask(model, max_turns))
    n = len(json.loads((processed / "anomalies.json").read_text(encoding="utf-8")))
    header = (
        "# Milestone 2: findings from the Log Analysis Agent\n\n"
        f"_Written by Claude ({model}) through the Claude Agent SDK on {datetime.now():%Y-%m-%d %H:%M}, "
        f"from the {n} alerts in `data/processed/anomalies.json`. The detection and every number come from the "
        "statistical engine (`python -m logpulse.early_warning`); the agent read the outputs, checked evidence "
        f"in the raw logs with read-only tools ({meta.get('turns')} turns), and wrote this text._\n\n"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(header + text.strip() + "\n", encoding="utf-8")
    print(f"wrote {out} ({meta})")
    return out


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m logpulse.agents.analyst", description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "docs" / "milestone2_findings.md"))
    ap.add_argument("--model", default=os.environ.get("LOGPULSE_MODEL", DEFAULT_MODEL))
    ap.add_argument("--max-turns", type=int, default=40)
    a = ap.parse_args(argv)
    run(Path(a.out), a.model, a.max_turns)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
