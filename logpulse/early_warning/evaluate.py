"""Check the alerts against loghub's anomaly_labels.txt and measure false alarms on held-out normal data."""

from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Optional

from logpulse.schemas import EarlyAnomaly

UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")


def load_labels(path: str | Path) -> list[str]:
    p = Path(path)
    return UUID_RE.findall(p.read_text(encoding="utf-8")) if p.exists() else []


def _file_of(a: EarlyAnomaly) -> Optional[str]:
    return next((e.source_file for e in a.evidence if e.source_file), None)


def evaluate(anomalies: list[EarlyAnomaly], labels: list[str], fit_files: list[str]) -> dict:
    spawn_alerts = [a for a in anomalies if a.signals[0].signal == "spawn_time"]
    labelled = set(labels)
    flagged_abnormal = {i for a in spawn_alerts if a.dataset_split == "abnormal" for i in a.instance_ids}
    tp = flagged_abnormal & labelled

    held_out_normal = [a for a in spawn_alerts if a.dataset_split == "normal" and _file_of(a) not in fit_files]
    in_sample_normal = [a for a in spawn_alerts if a.dataset_split == "normal" and _file_of(a) in fit_files]

    leads = [a.lead_time_s for a in spawn_alerts if a.dataset_split == "abnormal" and a.instance_ids[0] in labelled]

    # Early signals before each CRITICAL: alerts that fired in the hour before it.
    precursors = []
    for c in (a for a in anomalies if any(e.level == "CRITICAL" for e in a.evidence)):
        crit_ts = min(e.timestamp for e in c.evidence if e.level == "CRITICAL")
        before = [a for a in anomalies if a is not c and a.service == c.service
                  and crit_ts - timedelta(hours=1) <= (a.detected_at or a.window_start) < crit_ts]
        after = [a for a in anomalies if a is not c and a.service == c.service
                 and c.window_end <= a.window_start <= c.window_end + timedelta(minutes=10)]
        precursors.append({
            "critical_anomaly": c.anomaly_id,
            "critical_at": crit_ts.isoformat(),
            "alerts_in_hour_before": [{"anomaly_id": a.anomaly_id, "signal": a.signals[0].signal,
                                       "detected_at": (a.detected_at or a.window_start).isoformat(),
                                       "minutes_before": round((crit_ts - (a.detected_at or a.window_start)).total_seconds() / 60, 1)}
                                      for a in before],
            "followed_by": [{"anomaly_id": a.anomaly_id, "summary": a.summary} for a in after],
        })

    return {
        "labelled_instances": sorted(labelled),
        "spawn_alerts_abnormal": sorted(flagged_abnormal),
        "true_positives": sorted(tp),
        "flagged_not_labelled": sorted(flagged_abnormal - labelled),
        "missed": sorted(labelled - flagged_abnormal),
        "precision": round(len(tp) / len(flagged_abnormal), 3) if flagged_abnormal else None,
        "recall": round(len(tp) / len(labelled), 3) if labelled else None,
        "held_out_normal_spawn_false_alarms": [a.anomaly_id for a in held_out_normal],
        "in_sample_normal_spawn_alerts": [a.anomaly_id for a in in_sample_normal],
        "lead_time_s_labelled": leads,
        "alerts_by_split": dict(Counter(a.dataset_split or "unknown" for a in anomalies)),
        "alerts_by_signal": dict(Counter(a.signals[0].signal for a in anomalies)),
        "alerts_by_severity": dict(Counter(a.severity for a in anomalies)),
        "critical_precursors": precursors,
    }
