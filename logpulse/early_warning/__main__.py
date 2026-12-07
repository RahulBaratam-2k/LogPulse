"""python -m logpulse.early_warning  ->  anomalies.json, metrics.json, baseline.json, evaluation.json"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Optional

from logpulse.early_warning.engine import DEFAULT_FIT_FILE, WINDOW_S, build_metrics, detect, fit_baseline
from logpulse.early_warning.evaluate import evaluate, load_labels
from logpulse.io import read_jsonl, write_json
from logpulse.schemas import ParsedLog


def run(input_path: str | Path, out_dir: str | Path, fit_files: Optional[list[str]] = None,
        window_s: int = WINDOW_S, labels_path: str | Path = "data/raw/anomaly_labels.txt") -> dict:
    out = Path(out_dir)
    records = list(read_jsonl(input_path, ParsedLog))
    baseline = fit_baseline(records, fit_files or [DEFAULT_FIT_FILE], window_s)
    anomalies = detect(records, baseline)
    metrics = build_metrics(records, window_s)
    report = evaluate(anomalies, load_labels(labels_path), baseline.fit_files)

    write_json(out / "anomalies.json", anomalies)
    write_json(out / "metrics.json", metrics)
    (out / "baseline.json").write_text(json.dumps(baseline.describe(), indent=2) + "\n", encoding="utf-8")
    (out / "evaluation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return {"records": len(records), "anomalies": anomalies, "metrics": len(metrics),
            "baseline": baseline, "evaluation": report}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="LogPulse early-warning engine (Module 1A)")
    ap.add_argument("--input", default="data/processed/parsed_logs.jsonl")
    ap.add_argument("--out-dir", default="data/processed")
    ap.add_argument("--fit-file", action="append", help=f"source_file(s) to learn the baseline on (default {DEFAULT_FIT_FILE})")
    ap.add_argument("--window", type=int, default=WINDOW_S, help="window size in seconds (default 300)")
    ap.add_argument("--labels", default="data/raw/anomaly_labels.txt")
    a = ap.parse_args(argv)

    res = run(a.input, a.out_dir, a.fit_file, a.window, a.labels)
    ev = res["evaluation"]
    print(f"{res['records']:,} records -> {len(res['anomalies'])} alerts, {res['metrics']:,} metric points "
          f"(baseline: {', '.join(res['baseline'].fit_files)})")
    print(f"  by severity: {ev['alerts_by_severity']}   by signal: {ev['alerts_by_signal']}")
    if ev["labelled_instances"]:
        print(f"  labelled slow spawns: recall {ev['recall']}, precision {ev['precision']}, "
              f"lead time {ev['lead_time_s_labelled']} s; held-out normal false alarms: "
              f"{len(ev['held_out_normal_spawn_false_alarms'])}")
    for a_ in sorted(res["anomalies"], key=lambda x: -x.score)[:8]:
        print(f"  [{a_.severity:>6}] {a_.summary[:150]}")
    print(f"wrote {a.out_dir}/anomalies.json, metrics.json, baseline.json, evaluation.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
