"""python -m logpulse.dashboard: one self-contained HTML page for the Day 1 demo.

Reads data/processed/{parsed_logs.jsonl, anomalies.json, baseline.json, evaluation.json, summary.json}
(and docs/milestone2_findings.md if it exists) and writes data/processed/dashboard.html.
No server, no CDN: the data is embedded, so it opens from file:// and works offline.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Optional

from logpulse.early_warning.engine import ERROR_LEVELS, build_windows
from logpulse.early_warning.lifecycle import extract_spawns
from logpulse.io import read_jsonl
from logpulse.schemas import ParsedLog

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Path(__file__).with_name("dashboard_template.html")


def _headline_bullets(findings: Path) -> list[str]:
    if not findings.exists():
        return []
    text = findings.read_text(encoding="utf-8")
    m = re.search(r"^## Headline\s*\n(.*?)(?=^## )", text, flags=re.S | re.M)
    if not m:
        return []
    bullets = [re.sub(r"^\s*[-*]\s+", "", ln).strip() for ln in m.group(1).splitlines() if re.match(r"^\s*[-*]\s+", ln)]
    return [re.sub(r"\*\*(.+?)\*\*", r"\1", b).replace("`", "") for b in bullets]


def build_payload(processed: Path, findings: Path) -> dict:
    records = list(read_jsonl(processed / "parsed_logs.jsonl", ParsedLog))
    anomalies = json.loads((processed / "anomalies.json").read_text(encoding="utf-8"))
    baseline = json.loads((processed / "baseline.json").read_text(encoding="utf-8"))
    evaluation = json.loads((processed / "evaluation.json").read_text(encoding="utf-8"))
    window_s = baseline["window_s"]

    flagged = {i for a in anomalies if a["signals"][0]["signal"] == "spawn_time" for i in a["instance_ids"]}
    labelled = set(evaluation.get("labelled_instances", []))

    files = []
    for f, ws in sorted(build_windows(records, window_s).items(), key=lambda kv: kv[1][0].start):
        recs = [r for w in ws for rs in w.by_service.values() for r in rs]
        services = sorted({r.service for r in recs})
        windows = []
        for w in ws:
            rts = [r.response_time_s for rs in w.by_service.values() for r in rs if r.response_time_s is not None]
            windows.append({
                "t": w.start.isoformat(),
                "full": w.full,
                "counts": {s: len(w.by_service.get(s, [])) for s in services},
                "errors": sum(r.level in ERROR_LEVELS for rs in w.by_service.values() for r in rs),
                "rt_max": round(max(rts), 3) if rts else None,
            })
        spawns = extract_spawns(recs)
        files.append({
            "name": f,
            "split": recs[0].dataset_split if recs else None,
            "start": min(r.timestamp for r in recs).isoformat(),
            "end": max(r.timestamp for r in recs).isoformat(),
            "records": len(recs),
            "services": services,
            "windows": windows,
            "vms": [[s.start.isoformat(), s.spawn_s, s.instance_id,
                     int(s.instance_id in flagged), int(s.instance_id in labelled)] for s in spawns],
        })

    return {
        "window_s": window_s,
        "baseline": baseline,
        "evaluation": {k: v for k, v in evaluation.items() if k != "critical_precursors"},
        "precursors": evaluation.get("critical_precursors", []),
        "anomalies": anomalies,
        "files": files,
        "headline": _headline_bullets(findings),
    }


def render(payload: dict) -> str:
    data = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", data)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m logpulse.dashboard", description=__doc__.splitlines()[0])
    ap.add_argument("--processed", default=str(ROOT / "data" / "processed"))
    ap.add_argument("--findings", default=str(ROOT / "docs" / "milestone2_findings.md"))
    ap.add_argument("--out", default=str(ROOT / "data" / "processed" / "dashboard.html"))
    a = ap.parse_args(argv)
    html = render(build_payload(Path(a.processed), Path(a.findings)))
    Path(a.out).write_text(html, encoding="utf-8")
    print(f"wrote {a.out} ({len(html) // 1024} KB) - open it in a browser")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
