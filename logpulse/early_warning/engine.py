"""Module 1A: windowed baselines and the early-warning signal engine (the Log Analysis Agent).

How it works
------------
1. **Fit** a baseline on one normal file (default ``openstack_normal1.log``):
   - per VM: spawn time and claim-to-spawn wall time (mean, std);
   - per service and 5-minute window: log volume, warning ratio, expected error count,
     and the slowest API request.
2. **Detect** on every file. A signal fires when it is ``Z_ALERT`` (5) standard
   deviations from the baseline. ERROR/CRITICAL lines always fire, because the
   baseline expects almost none. A drop in volume fires too (a service going quiet).
3. **Merge** consecutive flagged windows with the same signals into one alert, and
   **tag** errors that recur (the same message at the same time every day is a
   scheduled event, not a surprise).

Everything is plain statistics, so every number in an alert can be traced back to
log lines. The Claude analyst (``logpulse.agents.analyst``) only explains the alerts.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import mean, pstdev
from typing import Iterable, Optional

from logpulse.explorer import headline, mask_message
from logpulse.early_warning.lifecycle import Spawn, extract_spawns
from logpulse.schemas import (
    EarlyAnomaly,
    Evidence,
    MetricPoint,
    ParsedLog,
    Severity,
    SignalScore,
    SignalType,
)

WINDOW_S = 300
Z_ALERT = 5.0
DEFAULT_FIT_FILE = "openstack_normal1.log"
ERROR_LEVELS = {"ERROR", "CRITICAL"}


# --------------------------------------------------------------------------- helpers


@dataclass
class Stat:
    """Mean and (floored) standard deviation of one baseline quantity."""

    mean: float
    std: float
    n: int = 0

    @classmethod
    def of(cls, values: list[float], floor: float = 0.0) -> "Stat":
        if not values:
            return cls(0.0, max(floor, 1e-9), 0)
        return cls(mean(values), max(pstdev(values), floor, 1e-9), len(values))

    def z(self, x: float) -> float:
        return (x - self.mean) / self.std


def score_from_z(z: float) -> float:
    """Map |z| to [0, 1]: z=5 -> 0.63, z=10 -> 0.86, z=20 -> 0.98."""
    return round(1.0 - math.exp(-abs(z) / 5.0), 3)


def severity_from_score(score: float) -> Severity:
    if score >= 0.85:
        return Severity.HIGH
    if score >= 0.65:
        return Severity.MEDIUM
    return Severity.LOW


def window_floor(ts: datetime, window_s: int) -> datetime:
    day = ts.replace(hour=0, minute=0, second=0, microsecond=0)
    secs = int((ts - day).total_seconds()) // window_s * window_s
    return day + timedelta(seconds=secs)


def q(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, max(0, math.ceil(p * len(s)) - 1))]


def to_evidence(r: ParsedLog) -> Evidence:
    return Evidence(
        timestamp=r.timestamp,
        service=r.service,
        level=r.level,
        message=headline(r.message)[:300],
        instance_id=r.instance_id,
        request_id=r.request_id,
        source_file=r.source_file,
        line_no=r.line_no,
    )


def error_key(message: str) -> str:
    """Masked first line, used to recognise the same error again."""
    return mask_message(headline(message))[:160]


# -------------------------------------------------------------------------- windows


@dataclass
class Window:
    source_file: str
    start: datetime
    full: bool                       # lies entirely inside the file's time range
    by_service: dict[str, list[ParsedLog]] = field(default_factory=lambda: defaultdict(list))


def build_windows(records: Iterable[ParsedLog], window_s: int = WINDOW_S) -> dict[str, list[Window]]:
    """Tumbling windows per source file, including empty ones, so a silent service shows up as 0."""
    per_file: dict[str, list[ParsedLog]] = defaultdict(list)
    for r in records:
        per_file[r.source_file or "unknown"].append(r)

    out: dict[str, list[Window]] = {}
    for f, recs in per_file.items():
        first = min(r.timestamp for r in recs)
        last = max(r.timestamp for r in recs)
        step = timedelta(seconds=window_s)
        windows: dict[datetime, Window] = {}
        t = window_floor(first, window_s)
        while t <= last:
            windows[t] = Window(f, t, full=(t >= first and t + step <= last))
            t += step
        for r in recs:
            windows[window_floor(r.timestamp, window_s)].by_service[r.service].append(r)
        out[f] = list(windows.values())
    return out


# ------------------------------------------------------------------------- baseline


@dataclass
class Baseline:
    fit_files: list[str]
    window_s: int
    spawn: Stat
    elapsed: Stat                                    # claim -> spawn line, wall clock
    rate: dict[str, Stat]                            # lines per window, per service
    warn_ratio: dict[str, Stat]
    err_per_window: dict[str, float]                 # expected ERROR/CRITICAL lines per window
    mean_total: dict[str, float]
    rt_max: Stat                                     # slowest API request per window
    known_errors: set[str]
    n_windows: int

    def describe(self) -> dict:
        return {
            "fit_files": self.fit_files,
            "window_s": self.window_s,
            "z_alert": Z_ALERT,
            "spawn_time_s": {"mean": round(self.spawn.mean, 3), "std": round(self.spawn.std, 3), "n": self.spawn.n,
                             "alert_above_s": round(self.spawn.mean + Z_ALERT * self.spawn.std, 2)},
            "claim_to_spawn_s": {"mean": round(self.elapsed.mean, 3), "std": round(self.elapsed.std, 3),
                                 "alert_after_s": round(self.elapsed.mean + Z_ALERT * self.elapsed.std, 2)},
            "lines_per_window": {s: {"mean": round(v.mean, 1), "std": round(v.std, 1)} for s, v in self.rate.items()},
            "slowest_request_per_window_s": {"mean": round(self.rt_max.mean, 3), "std": round(self.rt_max.std, 3)},
            "errors_per_window": {s: round(v, 4) for s, v in self.err_per_window.items()},
            "known_error_messages": sorted(self.known_errors),
            "windows": self.n_windows,
        }


def fit_baseline(
    records: list[ParsedLog], fit_files: Optional[list[str]] = None, window_s: int = WINDOW_S
) -> Baseline:
    """Learn the baseline from `fit_files` (default normal1; falls back to all normal records, then all)."""
    fit_files = fit_files or [DEFAULT_FIT_FILE]
    fit = [r for r in records if r.source_file in fit_files]
    if not fit:
        fit = [r for r in records if r.dataset_split == "normal"] or list(records)
        fit_files = sorted({r.source_file or "unknown" for r in fit})

    spawns = extract_spawns(fit)
    windows = [w for ws in build_windows(fit, window_s).values() for w in ws if w.full]
    services = sorted({r.service for r in fit})

    rate, warn, err, totals = {}, {}, {}, {}
    for s in services:
        counts = [len(w.by_service.get(s, [])) for w in windows]
        m = mean(counts) if counts else 0.0
        rate[s] = Stat.of(counts, floor=max(1.0, math.sqrt(m)))   # Poisson floor
        totals[s] = max(m, 1.0)
        ratios = [sum(r.level == "WARNING" for r in w.by_service[s]) / len(w.by_service[s])
                  for w in windows if w.by_service.get(s)]
        warn[s] = Stat.of(ratios, floor=1.0 / totals[s])
        n_err = sum(r.level in ERROR_LEVELS for r in fit if r.service == s)
        # never exactly zero, so a first error still gets a finite z-score
        err[s] = max(n_err, 0.5) / max(len(windows), 1)

    rt_maxes = []
    for w in windows:
        rts = [r.response_time_s for rs in w.by_service.values() for r in rs if r.response_time_s is not None]
        if rts:
            rt_maxes.append(max(rts))

    return Baseline(
        fit_files=fit_files,
        window_s=window_s,
        spawn=Stat.of([s.spawn_s for s in spawns], floor=0.1),
        elapsed=Stat.of([s.elapsed_s for s in spawns], floor=0.1),
        rate=rate,
        warn_ratio=warn,
        err_per_window=err,
        mean_total=totals,
        rt_max=Stat.of(rt_maxes, floor=0.05),
        known_errors={error_key(r.message) for r in fit if r.level in ERROR_LEVELS},
        n_windows=len(windows),
    )


# ------------------------------------------------------------------------ detection


def detect_spawns(spawns: list[Spawn], b: Baseline) -> list[EarlyAnomaly]:
    out = []
    alert_after = b.elapsed.mean + Z_ALERT * b.elapsed.std
    for s in spawns:
        z = b.spawn.z(s.spawn_s)
        if z < Z_ALERT:
            continue
        # Streaming view: the alert can fire as soon as the VM has been "in progress" longer
        # than any normal VM, long before nova-compute reports the final spawn time.
        detected = s.start + timedelta(seconds=alert_after)
        lead = (s.end - detected).total_seconds()
        score = score_from_z(z)
        out.append(
            EarlyAnomaly(
                anomaly_id=f"nova-compute-spawn-{s.instance_id}",
                window_start=s.start,
                window_end=s.end,
                window_size_s=max(1, round(s.elapsed_s)),
                service="nova-compute",
                signals=[SignalScore(signal=SignalType.SPAWN_TIME, observed=s.spawn_s,
                                     baseline_mean=round(b.spawn.mean, 3), baseline_std=round(b.spawn.std, 3),
                                     z_score=round(z, 2))],
                score=score,
                severity=severity_from_score(score),
                summary=(f"VM {s.instance_id[:8]} took {s.spawn_s:.1f} s to spawn, "
                         f"{s.spawn_s / b.spawn.mean:.1f}x the normal {b.spawn.mean:.1f} s (z = {z:.1f}); "
                         + (f"the alert could fire {lead:.0f} s before the spawn finished."
                            if lead > 0 else "it was only visible once the spawn finished.")),
                instance_ids=[s.instance_id],
                evidence=[to_evidence(r) for r in s.key_lines()],
                dataset_split=s.dataset_split,
                detected_at=detected if lead > 0 else s.end,
                lead_time_s=round(lead, 1) if lead > 0 else 0.0,
            )
        )
    return out


@dataclass
class _Hit:
    source_file: str
    service: str
    start: datetime
    signals: dict[str, SignalScore]
    records: list[ParsedLog]
    errors: list[ParsedLog]
    split: Optional[str]


def _window_hits(windows: dict[str, list[Window]], b: Baseline) -> list[_Hit]:
    hits = []
    rt_thresh = b.rt_max.mean + Z_ALERT * b.rt_max.std
    for f, ws in windows.items():
        services = sorted({s for w in ws for s in w.by_service})
        for w in ws:
            for s in services:
                recs = w.by_service.get(s, [])
                n = len(recs)
                sig: dict[str, SignalScore] = {}

                if w.full and s in b.rate:
                    st = b.rate[s]
                    z = st.z(n)
                    if abs(z) >= Z_ALERT:
                        sig["log_rate"] = SignalScore(signal=SignalType.LOG_RATE, observed=n,
                                                      baseline_mean=round(st.mean, 2),
                                                      baseline_std=round(st.std, 2), z_score=round(z, 2))
                if n and s in b.warn_ratio:
                    st = b.warn_ratio[s]
                    ratio = sum(r.level == "WARNING" for r in recs) / n
                    z = st.z(ratio)
                    if z >= Z_ALERT and n >= 10:
                        sig["warning_ratio"] = SignalScore(signal=SignalType.WARNING_RATIO, observed=round(ratio, 4),
                                                           baseline_mean=round(st.mean, 4),
                                                           baseline_std=round(st.std, 4), z_score=round(z, 2))
                rts = [r.response_time_s for r in recs if r.response_time_s is not None]
                if rts:
                    z = b.rt_max.z(max(rts))
                    if z >= Z_ALERT:
                        sig["response_time"] = SignalScore(signal=SignalType.RESPONSE_TIME, observed=round(max(rts), 3),
                                                           baseline_mean=round(b.rt_max.mean, 3),
                                                           baseline_std=round(b.rt_max.std, 3), z_score=round(z, 2))
                errors = [r for r in recs if r.level in ERROR_LEVELS]
                if errors:
                    # Reported as ERROR/CRITICAL lines per window (Poisson: std = sqrt(mean)), so that
                    # z = (observed - mean) / std holds for the numbers shown. A ratio would blow up
                    # in windows where the service is nearly silent.
                    lam = b.err_per_window.get(s, 0.5 / max(b.n_windows, 1))
                    z = (len(errors) - lam) / math.sqrt(lam)
                    sig["error_ratio"] = SignalScore(signal=SignalType.ERROR_RATIO, observed=len(errors),
                                                     baseline_mean=round(lam, 4),
                                                     baseline_std=round(math.sqrt(lam), 4), z_score=round(z, 2))
                    new = {error_key(r.message) for r in errors} - b.known_errors
                    if new:
                        sig["new_error_message"] = SignalScore(signal=SignalType.NEW_ERROR_MESSAGE, observed=len(new),
                                                               baseline_mean=0.0, baseline_std=0.0, z_score=round(z, 2))
                if sig:
                    slow = sorted((r for r in recs if r.response_time_s is not None and r.response_time_s >= rt_thresh),
                                  key=lambda r: -r.response_time_s)
                    hits.append(_Hit(f, s, w.start, sig, slow or recs, errors,
                                     recs[0].dataset_split if recs else None))
    return hits


def _summary(service: str, sig: dict[str, SignalScore], start: datetime, end: datetime,
             errors: list[ParsedLog], n_windows: int, window_s: int,
             observed: Optional[dict[str, list[float]]] = None) -> str:
    span = f"{start:%Y-%m-%d %H:%M} to {end:%H:%M}" if n_windows > 1 else f"{start:%Y-%m-%d %H:%M}"
    parts = []
    order = sorted(sig.values(), key=lambda s: -abs(s.z_score))
    for s in order:
        t = s.signal
        if t == "error_ratio":
            levels = Counter(r.level for r in errors)
            lv = ", ".join(f"{k} {v}" for k, v in sorted(levels.items()))
            parts.append(f"{lv} in {service}: \"{headline(errors[0].message)[:110]}\"")
        elif t == "new_error_message":
            parts.append("an error message never seen in the baseline")
        elif t == "log_rate":
            per = f"{window_s // 60} min"
            vals = (observed or {}).get("log_rate") or [s.observed]
            seen = f"{min(vals):.0f}" if min(vals) == max(vals) else f"{min(vals):.0f}-{max(vals):.0f}"
            if s.z_score < 0:
                parts.append(f"{service} went quiet: {seen} lines per {per} against a normal {s.baseline_mean:.0f}")
            else:
                parts.append(f"{service} volume burst: {seen} lines per {per} against a normal {s.baseline_mean:.0f}")
        elif t == "response_time":
            parts.append(f"slowest API request took {s.observed:.2f} s (normal worst-per-window {s.baseline_mean:.2f} s)")
        elif t == "warning_ratio":
            parts.append(f"warning ratio {s.observed:.1%} (normal {s.baseline_mean:.1%})")
    text = f"{span}: " + "; ".join(parts)
    if n_windows > 1:
        text += f" (for {n_windows * window_s // 60} min)"
    return text


def detect_windows(windows: dict[str, list[Window]], b: Baseline) -> list[EarlyAnomaly]:
    hits = sorted(_window_hits(windows, b), key=lambda h: (h.source_file, h.service, h.start))
    step = timedelta(seconds=b.window_s)

    groups: list[list[_Hit]] = []
    for h in hits:
        g = groups[-1] if groups else None
        if (g and g[-1].source_file == h.source_file and g[-1].service == h.service
                and g[-1].start + step == h.start and set(g[-1].signals) == set(h.signals)):
            g.append(h)
        else:
            groups.append([h])

    out = []
    for g in groups:
        merged: dict[str, SignalScore] = {}
        for h in g:
            for k, s in h.signals.items():
                if k not in merged or abs(s.z_score) > abs(merged[k].z_score):
                    merged[k] = s
        signals = sorted(merged.values(), key=lambda s: -abs(s.z_score))
        errors = [r for h in g for r in h.errors]
        start, end = g[0].start, g[-1].start + step
        top = max(abs(s.z_score) for s in signals)
        score = score_from_z(top)
        sev = severity_from_score(score)
        if any(r.level == "CRITICAL" for r in errors):
            sev = Severity.HIGH
        elif errors and sev == Severity.LOW:
            sev = Severity.MEDIUM
        elif set(merged) == {"response_time"} and sev == Severity.HIGH:
            sev = Severity.MEDIUM    # one slow request on its own is a warning, not an incident
        ev_recs = (errors or []) + [r for h in g for r in h.records if r not in errors]
        evidence = [to_evidence(r) for r in ev_recs[:5]]
        instances = sorted({r.instance_id for h in g for r in h.records + h.errors if r.instance_id})[:10]
        first_ts = min((r.timestamp for r in errors), default=None)
        out.append(
            EarlyAnomaly(
                anomaly_id=f"{g[0].service}-{start.isoformat()}",
                window_start=start,
                window_end=end,
                window_size_s=b.window_s * len(g),
                service=g[0].service,
                signals=signals,
                score=score,
                severity=sev,
                summary=_summary(g[0].service, merged, start, end, errors, len(g), b.window_s,
                                 {k: [h.signals[k].observed for h in g] for k in merged}),
                instance_ids=instances,
                evidence=evidence,
                dataset_split=next((h.split for h in g if h.split), None),
                detected_at=first_ts or (g[0].start + step),
            )
        )
    return out


def tag_recurring(anomalies: list[EarlyAnomaly], tolerance_min: int = 10) -> None:
    """Mark error alerts whose message keeps coming back.

    - ``recurring_daily``: same message on 2+ different days at the same time of day
      (a scheduled event, e.g. log rotation at 06:25). Kept at its severity, but now predictable.
    - ``recurring``: same message 3+ times at varying times; it clears by itself, so it is lowered to low.
    """
    by_key: dict[str, list[EarlyAnomaly]] = defaultdict(list)
    for a in anomalies:
        errs = [e for e in a.evidence if e.level in ERROR_LEVELS]
        if errs:
            by_key[error_key(errs[0].message)].append(a)

    for key, group in by_key.items():
        times = [next(e.timestamp for e in a.evidence if e.level in ERROR_LEVELS) for a in group]
        days = {t.date() for t in times}
        minutes = [t.hour * 60 + t.minute for t in times]
        if len(days) >= 2 and max(minutes) - min(minutes) <= tolerance_min:
            hhmm = f"{min(minutes) // 60:02d}:{min(minutes) % 60:02d}"
            nxt = max(times).date() + timedelta(days=1)
            for a in group:
                a.tags.append("recurring_daily")
                a.summary += f" [recurring daily at {hhmm} on {len(days)} days; next expected {nxt} {hhmm}]"
        elif len(group) >= 3:
            for a in group:
                a.tags.append("recurring")
                a.severity = Severity.LOW.value
                a.summary += f" [recurring: same error {len(group)} times, clears by itself]"


def detect(records: list[ParsedLog], baseline: Baseline) -> list[EarlyAnomaly]:
    anomalies = detect_spawns(extract_spawns(records), baseline)
    anomalies += detect_windows(build_windows(records, baseline.window_s), baseline)
    tag_recurring(anomalies)
    anomalies.sort(key=lambda a: (a.window_start, a.anomaly_id))
    return anomalies


# -------------------------------------------------------------------------- metrics


def build_metrics(records: list[ParsedLog], window_s: int = WINDOW_S) -> list[MetricPoint]:
    """Per-window trend points, for all services combined (service=None) and each service."""
    spawn_at: dict[tuple[str, datetime], list[float]] = defaultdict(list)
    for s in extract_spawns(records):
        spawn_at[(s.source_file or "unknown", window_floor(s.end, window_s))].append(s.spawn_s)

    points = []
    for f, ws in build_windows(records, window_s).items():
        services = sorted({s for w in ws for s in w.by_service})
        split = next((r.dataset_split for w in ws for rs in w.by_service.values() for r in rs[:1]), None)
        for w in ws:
            groups = {None: [r for rs in w.by_service.values() for r in rs]}
            groups.update({s: w.by_service.get(s, []) for s in services})
            spawns = spawn_at.get((f, w.start), [])
            for svc, recs in groups.items():
                rts = [r.response_time_s for r in recs if r.response_time_s is not None]
                with_spawn = svc in (None, "nova-compute")
                points.append(
                    MetricPoint(
                        window_start=w.start,
                        window_size_s=window_s,
                        service=svc,
                        total=len(recs),
                        error_count=sum(r.level in ERROR_LEVELS for r in recs),
                        warning_count=sum(r.level == "WARNING" for r in recs),
                        avg_response_time_s=round(mean(rts), 4) if rts else None,
                        p95_response_time_s=round(q(rts, 0.95), 4) if rts else None,
                        spawn_count=len(spawns) if with_spawn else 0,
                        max_spawn_time_s=max(spawns) if (with_spawn and spawns) else None,
                        dataset_split=split,
                    )
                )
    points.sort(key=lambda p: (p.window_start, p.service or ""))
    return points
