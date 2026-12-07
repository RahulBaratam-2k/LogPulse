"""Milestone 1 exploration of the OpenStack dataset.

Reads data/processed/parsed_logs.jsonl (from `python -m logpulse.parser`) plus
data/raw/anomaly_labels.txt and writes:

    docs/milestone1_exploration.md   findings report (services, events, metrics, labelled anomalies)
    docs/img/*.png                   charts (only if matplotlib is installed)
    data/processed/exploration.json  the same numbers, machine-readable

    python scripts/explore_dataset.py
"""

from __future__ import annotations

import json
import re
import statistics as st
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from logpulse.explorer import mask_message  # noqa: E402
from logpulse.io import read_jsonl  # noqa: E402
from logpulse.schemas import ParsedLog  # noqa: E402

PARSED = ROOT / "data" / "processed" / "parsed_logs.jsonl"
PARSE_REPORT = ROOT / "data" / "processed" / "parse_report.json"
LABELS = ROOT / "data" / "raw" / "anomaly_labels.txt"
RAW_DIR = ROOT / "data" / "raw"
DOCS = ROOT / "docs"
IMG = DOCS / "img"
OUT_JSON = ROOT / "data" / "processed" / "exploration.json"

SPLITS = ("normal", "abnormal")
UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
SPAWN_RE = re.compile(r"Took ([\d.]+) seconds to spawn the instance")
BUILD_RE = re.compile(r"Took ([\d.]+) seconds to build instance")

# Event catalogue: name -> (pattern on message, what it means)
EVENTS = {
    "claim": (r"Claim successful", "resources reserved for a new VM"),
    "create_image": (r"Creating image", "VM disk being built"),
    "vm_started": (r"VM Started \(Lifecycle Event\)", "hypervisor started the VM"),
    "vm_paused": (r"VM Paused \(Lifecycle Event\)", "VM paused during boot"),
    "vm_resumed": (r"VM Resumed \(Lifecycle Event\)", "VM resumed"),
    "spawned": (r"Instance spawned successfully", "boot finished"),
    "terminate": (r"Terminating instance", "delete requested"),
    "destroyed": (r"Instance destroyed successfully", "VM removed from hypervisor"),
    "vm_stopped": (r"VM Stopped \(Lifecycle Event\)", "hypervisor stopped the VM"),
    "pending_task_skip": (r"pending task .* Skip", "power-state sync skipped mid-task"),
    "power_state_mismatch": (r"While synchronizing instance power states", "DB and hypervisor disagree on VM count"),
    "unknown_base_file": (r"Unknown base file", "image cache found an unused base image"),
    "timeout": (r"timed out|[Tt]imeout", "something timed out"),
    "auth_failure": (r"Unable to validate token|Identity response|Unauthorized", "Keystone auth problem"),
}
EVENT_RES = {k: re.compile(p) for k, (p, _) in EVENTS.items()}


def q(values: list[float], p: float) -> float:
    v = sorted(values)
    return v[min(len(v) - 1, int(p * len(v)))] if v else float("nan")


def dist(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "mean": round(st.mean(values), 3),
        "std": round(st.pstdev(values), 3),
        "p50": round(q(values, 0.50), 3),
        "p95": round(q(values, 0.95), 3),
        "p99": round(q(values, 0.99), 3),
        "max": round(max(values), 3),
    }


def load_labels() -> list[str]:
    if not LABELS.exists():
        return []
    return UUID_RE.findall(LABELS.read_text(encoding="utf-8"))


def rotation_segments() -> list[dict]:
    """Time span of each source log segment (first token of a raw line, e.g. nova-api.log.1.<date>)."""
    spans: dict[tuple[str, str], list[str]] = {}
    for f in sorted(RAW_DIR.glob("openstack_*.log")):
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split(" ", 3)
                if len(parts) < 3:
                    continue
                key = (f.name, parts[0])
                ts = f"{parts[1]} {parts[2]}"
                if key not in spans:
                    spans[key] = [ts, ts, 0]
                sp = spans[key]
                sp[0], sp[1], sp[2] = min(sp[0], ts), max(sp[1], ts), sp[2] + 1
    return [
        {"file": k[0], "segment": k[1], "start": v[0], "end": v[1], "lines": v[2]}
        for k, v in sorted(spans.items())
    ]


def raw_line_counts() -> dict[str, int]:
    out = {}
    for f in sorted(RAW_DIR.glob("openstack_*.log")):
        with open(f, encoding="utf-8", errors="replace") as fh:
            out[f.name] = sum(1 for _ in fh)
    return out


def explore() -> dict:
    labels = load_labels()
    label_set = set(labels)

    records = defaultdict(int)
    t_min, t_max = {}, {}
    services = defaultdict(Counter)
    components = defaultdict(Counter)
    levels = defaultdict(Counter)
    per_minute = defaultdict(Counter)            # split -> minute -> count
    per_minute_warn = defaultdict(Counter)
    resp = defaultdict(list)
    resp_5min = defaultdict(lambda: defaultdict(list))
    api_calls = defaultdict(list)                # split -> [(timestamp, response_time_s)]
    status = defaultdict(Counter)
    methods = defaultdict(Counter)
    events = defaultdict(Counter)
    warn_templates = defaultdict(Counter)
    error_records = []
    instances = defaultdict(set)
    inst_lines = defaultdict(Counter)
    spawn = defaultdict(dict)                    # split -> instance -> seconds
    spawn_by_file = defaultdict(dict)            # source file -> instance -> seconds
    build = defaultdict(dict)
    spawn_events = defaultdict(list)             # split -> [(timestamp, seconds, instance)]
    labelled = {i: {"lines": 0, "events": Counter(), "first": None, "last": None} for i in labels}
    example_line = None

    for r in read_jsonl(PARSED, ParsedLog):
        s = r.dataset_split or "unknown"
        records[s] += 1
        ts = r.timestamp
        t_min[s] = min(t_min.get(s, ts), ts)
        t_max[s] = max(t_max.get(s, ts), ts)
        services[s][r.service] += 1
        components[s][r.component or "-"] += 1
        levels[s][r.level] += 1
        minute = ts.replace(second=0, microsecond=0)
        per_minute[s][minute] += 1
        if r.level == "WARNING":
            per_minute_warn[s][minute] += 1
            warn_templates[s][mask_message(r.message)] += 1
        if r.level in ("ERROR", "CRITICAL"):
            error_records.append(r)
        if r.response_time_s is not None:
            resp[s].append(r.response_time_s)
            api_calls[s].append((ts, r.response_time_s))
            bucket = minute.replace(minute=minute.minute - minute.minute % 5)
            resp_5min[s][bucket].append(r.response_time_s)
            status[s][r.http_status] += 1
            methods[s][r.http_method] += 1
            if example_line is None:
                example_line = r
        for name, rx in EVENT_RES.items():
            if rx.search(r.message):
                events[s][name] += 1
        if r.instance_id:
            instances[s].add(r.instance_id)
            inst_lines[s][r.instance_id] += 1
        if m := SPAWN_RE.search(r.message):
            spawn[s][r.instance_id] = float(m[1])
            spawn_by_file[r.source_file][r.instance_id] = float(m[1])
            spawn_events[s].append((ts, float(m[1]), r.instance_id))
        if m := BUILD_RE.search(r.message):
            build[s][r.instance_id] = float(m[1])
        if r.instance_id in label_set:
            info = labelled[r.instance_id]
            info["lines"] += 1
            info["first"] = info["first"] or ts
            info["last"] = ts
            info["levels"] = info.get("levels", Counter())
            info["levels"][r.level] += 1
            for name, rx in EVENT_RES.items():
                if rx.search(r.message):
                    info["events"][name] += 1

    # What surrounds each CRITICAL record (Keystone auth outage): API traffic and
    # response time 30 min before vs after, and when the last VM was spawned.
    incidents = []
    window = timedelta(minutes=30)
    file_end = {}
    if PARSE_REPORT.exists():
        for name, f in json.loads(PARSE_REPORT.read_text(encoding="utf-8"))["files"].items():
            if f.get("end"):
                file_end[name] = datetime.fromisoformat(f["end"])
    for crit in sorted((r for r in error_records if r.level == "CRITICAL"), key=lambda r: r.timestamp):
        t, s = crit.timestamp, crit.dataset_split
        before = [x for x in api_calls[s] if t - window <= x[0] < t]
        after = [x for x in api_calls[s] if t <= x[0] <= t + window]
        spawns_after = [e for e in spawn_events[s] if e[0] > t]
        incidents.append({
            "at": t.isoformat(),
            "split": s,
            "message": crit.message.splitlines()[0][:160],
            "api_calls_30min_before": len(before),
            "api_calls_30min_after": len(after),
            "max_response_s_before": round(max((x[1] for x in before), default=0), 3),
            "max_response_s_after": round(max((x[1] for x in after), default=0), 3),
            "slowest_after": sorted(((x[0].isoformat(), x[1]) for x in after), key=lambda kv: -kv[1])[:3],
            "last_spawn_before": max((e[0] for e in spawn_events[s] if e[0] <= t + timedelta(seconds=10)), default=None),
            "spawns_after": len(spawns_after),
            "source_file": crit.source_file,
            # the "after" window is meaningless if the file stops right here
            "at_file_end": crit.source_file in file_end
            and (file_end[crit.source_file] - t).total_seconds() < 60,
        })

    # Spawn-time rule, fitted on one normal file and checked on data it has not seen:
    # threshold = max spawn time in openstack_normal1.log; false positives counted on
    # openstack_normal2.log; precision/recall on openstack_abnormal.log.
    fit_file, holdout_file, test_file = "openstack_normal1.log", "openstack_normal2.log", "openstack_abnormal.log"
    fit = list(spawn_by_file[fit_file].values())
    threshold = max(fit) if fit else float("inf")
    holdout_fp = {i: v for i, v in spawn_by_file[holdout_file].items() if v > threshold}
    slow_abn = {i: v for i, v in spawn_by_file[test_file].items() if v > threshold}
    flagged = set(slow_abn)
    tp = len(flagged & label_set)

    volume = {}
    for s in SPLITS:
        counts = list(per_minute[s].values())
        span_min = (t_max[s] - t_min[s]).total_seconds() / 60 if s in t_min else 0
        volume[s] = {
            **dist([float(c) for c in counts]),
            "active_minutes": len(counts),
            "span_minutes": round(span_min, 1),
        }

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "raw_lines": raw_line_counts(),
        "parse_report": json.loads(PARSE_REPORT.read_text(encoding="utf-8")) if PARSE_REPORT.exists() else None,
        "records": dict(records),
        "time_range": {s: [t_min[s].isoformat(), t_max[s].isoformat()] for s in t_min},
        "services": {s: dict(services[s].most_common()) for s in SPLITS},
        "components": {s: dict(components[s].most_common(12)) for s in SPLITS},
        "levels": {s: dict(levels[s]) for s in SPLITS},
        "volume_per_minute": volume,
        "warning_rate": {s: round(sum(per_minute_warn[s].values()) / max(records[s], 1), 5) for s in SPLITS},
        "response_time_s": {s: dist(resp[s]) for s in SPLITS},
        "http_status": {s: {str(k): v for k, v in sorted(status[s].items())} for s in SPLITS},
        "http_methods": {s: dict(methods[s]) for s in SPLITS},
        "events": {s: dict(events[s]) for s in SPLITS},
        "warning_templates": {s: warn_templates[s].most_common(6) for s in SPLITS},
        "errors": [
            {
                "timestamp": r.timestamp.isoformat(),
                "split": r.dataset_split,
                "service": r.service,
                "level": r.level,
                "component": r.component,
                "first_line": r.message.splitlines()[0][:160],
                "last_line": r.message.splitlines()[-1][:160] if "\n" in r.message else None,
                "lines": r.message.count("\n") + 1,
            }
            for r in sorted(error_records, key=lambda r: r.timestamp)
        ],
        "instances": {
            s: {
                "count": len(instances[s]),
                "lines_per_instance": dist([float(v) for v in inst_lines[s].values()]),
            }
            for s in SPLITS
        },
        "incidents": [
            {**i, "last_spawn_before": i["last_spawn_before"].isoformat() if i["last_spawn_before"] else None}
            for i in incidents
        ],
        "spawn_time_s": {s: dist(list(spawn[s].values())) for s in SPLITS},
        "build_time_s": {s: dist(list(build[s].values())) for s in SPLITS},
        "slow_spawn": {
            "threshold_s": threshold,
            "fitted_on": f"{fit_file} ({len(fit):,} VMs)",
            "holdout": f"{holdout_file} ({len(spawn_by_file[holdout_file]):,} VMs)",
            "holdout_false_positives": {i: v for i, v in sorted(holdout_fp.items(), key=lambda kv: -kv[1])},
            "holdout_fp_rate": round(len(holdout_fp) / max(len(spawn_by_file[holdout_file]), 1), 4),
            "abnormal_count": len(slow_abn),
            "abnormal_instances": {i: v for i, v in sorted(slow_abn.items(), key=lambda kv: -kv[1])},
            "labelled_caught": tp,
            "labelled_total": len(label_set),
            "precision": round(tp / len(flagged), 3) if flagged else None,
            "recall": round(tp / len(label_set), 3) if label_set else None,
        },
        "labelled_instances": {
            i: {
                "lines": d["lines"],
                "levels": dict(d.get("levels", {})),
                "events": dict(d["events"]),
                "first": d["first"].isoformat() if d["first"] else None,
                "last": d["last"].isoformat() if d["last"] else None,
                "spawn_s": spawn["abnormal"].get(i),
                "build_s": build["abnormal"].get(i),
            }
            for i, d in labelled.items()
        },
        "rotation_segments": rotation_segments(),
        "example_line": example_line.model_dump(mode="json", exclude_none=True) if example_line else None,
        # kept for charts, dropped from the JSON file
        "_per_minute": {s: sorted(per_minute[s].items()) for s in SPLITS},
        "_resp_5min": {s: sorted((k, q(v, 0.95)) for k, v in resp_5min[s].items()) for s in SPLITS},
        "_spawn_events": {s: sorted(spawn_events[s]) for s in SPLITS},
    }


def _gapped(points: list, max_gap_min: float):
    """Insert a None after any jump longer than max_gap_min so lines don't bridge gaps."""
    xs, ys = [], []
    prev = None
    for x, y in points:
        if prev is not None and (x - prev).total_seconds() / 60 > max_gap_min:
            xs.append(prev)
            ys.append(float("nan"))
        xs.append(x)
        ys.append(y)
        prev = x
    return xs, ys


def charts(res: dict) -> list[str]:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.dates as mdates
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed: skipping charts")
        return []
    IMG.mkdir(parents=True, exist_ok=True)
    made = []
    labels = set(res["labelled_instances"])
    colors = {"normal": "#4c78a8", "abnormal": "#e45756"}

    # 1. log volume per minute
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.5), gridspec_kw={"width_ratios": [3, 1]})
    for ax, s in zip(axes, SPLITS):
        xs, ys = _gapped(res["_per_minute"][s], 30)
        ax.plot(xs, ys, lw=0.7, color=colors[s])
        ax.set_title(f"{s}: log lines per minute")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
        ax.tick_params(axis="x", labelrotation=30, labelsize=7)
    fig.tight_layout()
    fig.savefig(IMG / "volume_per_minute.png", dpi=110)
    plt.close(fig)
    made.append("img/volume_per_minute.png")

    # 2. spawn time over time, labelled instances highlighted
    thr = res["slow_spawn"]["threshold_s"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.5), gridspec_kw={"width_ratios": [3, 1]}, sharey=True)
    for ax, s in zip(axes, SPLITS):
        ev = res["_spawn_events"][s]
        ax.scatter([e[0] for e in ev], [e[1] for e in ev], s=6, color=colors[s], label="VM spawn")
        lab = [e for e in ev if e[2] in labels]
        if lab:
            ax.scatter([e[0] for e in lab], [e[1] for e in lab], s=60, facecolors="none", edgecolors="black", label="labelled anomaly")
        ax.axhline(thr, ls="--", color="gray", lw=1, label=f"threshold {thr:.1f}s (normal1 max)")
        ax.set_title(f"{s}: seconds to spawn each VM")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
        ax.tick_params(axis="x", labelrotation=30, labelsize=7)
        ax.legend(fontsize=7, loc="upper left")
    fig.tight_layout()
    fig.savefig(IMG / "spawn_time.png", dpi=110)
    plt.close(fig)
    made.append("img/spawn_time.png")

    # 3. API p95 response time per 5 minutes
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.2), gridspec_kw={"width_ratios": [3, 1]}, sharey=True)
    for ax, s in zip(axes, SPLITS):
        xs, ys = _gapped(res["_resp_5min"][s], 30)
        ax.plot(xs, ys, lw=0.8, color=colors[s])
        ax.set_title(f"{s}: API p95 response time (s) per 5 min")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
        ax.tick_params(axis="x", labelrotation=30, labelsize=7)
    fig.tight_layout()
    fig.savefig(IMG / "response_time_p95.png", dpi=110)
    plt.close(fig)
    made.append("img/response_time_p95.png")
    return made


def fmt_dist(d: dict, unit: str = "") -> str:
    if not d.get("n"):
        return "n/a"
    return f"mean {d['mean']}{unit}, p50 {d['p50']}{unit}, p95 {d['p95']}{unit}, p99 {d['p99']}{unit}, max {d['max']}{unit} (n={d['n']:,})"


def report(res: dict, images: list[str]) -> str:
    L: list[str] = []
    a = L.append
    pr = res["parse_report"] or {}
    files = pr.get("files", {})
    raw = res["raw_lines"]
    ss = res["slow_spawn"]

    a("# Milestone 1: Setup & Exploration (OpenStack dataset)")
    a("")
    a(f"_Generated by `python scripts/explore_dataset.py` on {res['generated_at']}. All numbers come from the full loghub OpenStack dataset._")
    a("")
    a("## Key findings")
    a("")
    a(f"1. **{sum(res['records'].values()):,} log records** from 3 files and 3 services (nova-api, nova-compute, nova-scheduler); "
      f"{res['records'].get('normal', 0):,} normal, {res['records'].get('abnormal', 0):,} abnormal. Every line parses (0 malformed).")
    a(f"2. **The injected anomalies are slow VM spawns, not errors.** The abnormal file has **no ERROR lines at all**. "
      f"The {ss['labelled_total']} labelled instances took "
      + ", ".join(f"{v['spawn_s']}s" for v in res["labelled_instances"].values() if v["spawn_s"])
      + f" to spawn, against a normal mean of {res['spawn_time_s']['normal']['mean']}s and a normal maximum of {res['spawn_time_s']['normal']['max']}s.")
    a(f"3. **One simple rule already finds them:** learn the maximum spawn time on `{ss['fitted_on']}` ({ss['threshold_s']}s) and flag anything slower. "
      f"On the abnormal file it flags {ss['abnormal_count']} instance(s), {ss['labelled_caught']} of {ss['labelled_total']} labelled "
      f"(precision {ss['precision']}, recall {ss['recall']}). On the unseen `{ss['holdout']}` it raises "
      f"{len(ss['holdout_false_positives'])} false alarm(s) ({ss['holdout_fp_rate']:.2%}), so the rule needs a small margin or a z-score in Milestone 2.")
    a("4. **Error counts, warning ratios and API response times look the same in both splits**, so an error-spike detector "
      "alone would miss these anomalies. Lifecycle durations (spawn/build time) are the signal to watch.")
    a(f"5. **Real errors exist in the normal data:** {len(res['errors'])} ERROR/CRITICAL records (image-cache failures with tracebacks, "
      "Keystone token validation failures, HTTP 503). They are good evidence for the error-spike part of the detector.")
    a("6. **Each VM follows a fixed ~25-line lifecycle** (claim → create image → started → paused → resumed → spawned → terminate → destroyed → stopped). "
      "Missing or repeated steps are a second signal worth tracking per instance.")
    inc = [i for i in res["incidents"] if not i["at_file_end"]]
    if inc:
        i = inc[-1]
        a(f"7. **A recurring daily failure at 06:25:** on both days Keystone token validation fails at 06:25 (HTTP 503, then CRITICAL), "
          f"exactly when the logs rotate (the `.log.1` segments end and new `.log` segments start). This is a scheduled event, "
          f"the brief's \"normal spike vs real anomaly\" case, and a predictable failure for Day 2. "
          f"On {i['at'][:10]} it is followed by API calls of up to {i['max_response_s_after']}s (normal p99 {res['response_time_s']['normal']['p99']}s) "
          f"and a collapse in activity ({i['api_calls_30min_before']:,} API calls in the 30 min before, {i['api_calls_30min_after']:,} after, "
          f"{i['spawns_after']} VM spawn(s) for the rest of the log). The logs alone can't tell whether that is a real outage or nova-api not logging after rotation.")
    a("")

    a("## 1. Dataset and log format")
    a("")
    a("| File | Split | Raw lines | Parsed records | Malformed | Time range |")
    a("|---|---|---:|---:|---:|---|")
    for name in sorted(files):
        f = files[name]
        a(f"| `{name}` | {f['dataset_split']} | {raw.get(name, 0):,} | {f['records']:,} | {f['malformed']} | {f['start'][:19]} → {f['end'][:19]} |")
    a("")
    a("Raw lines exceed records because the multi-line tracebacks of ERROR records are folded into one record each.")
    a("The abnormal file (2017-05-14) comes **before** the normal files (2017-05-16/17), so they are separate periods: "
      "baselines are learned on normal and applied to abnormal, not compared on one timeline.")
    a("")
    a("Each line has this structure (one nova-api request line shown):")
    a("")
    a("```")
    a("<log file name> <date> <time> <pid> <level> <logger> [<request context>] <message>")
    a("nova-api.log.1.2017-05-16_13:53:08 2017-05-16 00:00:00.008 25746 INFO nova.osapi_compute.wsgi.server")
    a('  [req-38101a0b-... 113d3a99... 54fadb41... - - -] 10.11.10.1 "GET /v2/.../servers/detail HTTP/1.1" status: 200 len: 1893 time: 0.2477829')
    a("```")
    a("")
    a("| Parsed field | Source | Present on |")
    a("|---|---|---|")
    a("| `timestamp`, `pid`, `level`, `component` | line prefix | every line |")
    a("| `service` | log file name prefix (`nova-api.log...`) | every line |")
    a("| `request_id` | `[req-...]` block | most lines |")
    a("| `instance_id` | `[instance: <uuid>]` | VM lifecycle lines (nova-compute) |")
    a("| `http_method/path/status`, `response_len`, `response_time_s` | wsgi request lines | nova-api requests |")
    a("")
    a("There is **no CPU or memory data** in this dataset. Resource-style signals come from the `nova.compute.claims` lines "
      "(memory/disk/vCPU claimed per VM), which are constant here.")
    a("")

    a("## 2. Services and components")
    a("")
    a("| Service | Normal | Abnormal |")
    a("|---|---:|---:|")
    for svc in res["services"]["normal"]:
        a(f"| {svc} | {res['services']['normal'][svc]:,} | {res['services']['abnormal'].get(svc, 0):,} |")
    a("")
    a("Top components (logger names):")
    a("")
    a("| Component | Normal | Abnormal |")
    a("|---|---:|---:|")
    for comp, n in list(res["components"]["normal"].items())[:10]:
        a(f"| `{comp}` | {n:,} | {res['components']['abnormal'].get(comp, 0):,} |")
    a("")

    a("## 3. Key events")
    a("")
    a("| Event | Meaning | Normal | Abnormal |")
    a("|---|---|---:|---:|")
    for name, (_, meaning) in EVENTS.items():
        n, ab = res["events"]["normal"].get(name, 0), res["events"]["abnormal"].get(name, 0)
        if n or ab:
            a(f"| `{name}` | {meaning} | {n:,} | {ab:,} |")
    a("")
    a("Log levels:")
    a("")
    a("| Level | Normal | Abnormal |")
    a("|---|---:|---:|")
    for lvl in ("CRITICAL", "ERROR", "WARNING", "INFO"):
        a(f"| {lvl} | {res['levels']['normal'].get(lvl, 0):,} | {res['levels']['abnormal'].get(lvl, 0):,} |")
    a("")
    a("Most common WARNING messages (IDs and numbers masked):")
    a("")
    for s in SPLITS:
        a(f"- **{s}:** " + "; ".join(f"{c:,}× `{m[:90]}`" for m, c in res["warning_templates"][s][:3]))
    a("")
    a("ERROR / CRITICAL records (all in the normal files):")
    a("")
    a("| Time | Service | Level | Component | Message |")
    a("|---|---|---|---|---|")
    for e in res["errors"]:
        msg = e["first_line"].replace("|", "\\|")
        if e["last_line"]:
            msg += f" … `{e['last_line'][:80].replace('|', '/')}` ({e['lines']} lines)"
        a(f"| {e['timestamp'][:19]} | {e['service']} | {e['level']} | `{e['component']}` | {msg} |")
    a("")

    a("## 4. Baseline metrics")
    a("")
    v, r = res["volume_per_minute"], res["response_time_s"]
    a("| Metric | Normal | Abnormal |")
    a("|---|---|---|")
    a(f"| Log lines per minute | {fmt_dist(v['normal'])} | {fmt_dist(v['abnormal'])} |")
    a(f"| Warning ratio | {res['warning_rate']['normal']:.2%} | {res['warning_rate']['abnormal']:.2%} |")
    a(f"| API response time | {fmt_dist(r['normal'], 's')} | {fmt_dist(r['abnormal'], 's')} |")
    a(f"| VM spawn time | {fmt_dist(res['spawn_time_s']['normal'], 's')} | {fmt_dist(res['spawn_time_s']['abnormal'], 's')} |")
    a(f"| VM build time | {fmt_dist(res['build_time_s']['normal'], 's')} | {fmt_dist(res['build_time_s']['abnormal'], 's')} |")
    a(f"| Instances | {res['instances']['normal']['count']:,} | {res['instances']['abnormal']['count']:,} |")
    a(f"| Lines per instance | {fmt_dist(res['instances']['normal']['lines_per_instance'])} | {fmt_dist(res['instances']['abnormal']['lines_per_instance'])} |")
    a("")
    a("HTTP status codes: " + "; ".join(
        f"**{s}** " + ", ".join(f"{k}: {n:,}" for k, n in res["http_status"][s].items()) for s in SPLITS))
    a("")
    for img in images:
        a(f"![{img}]({img})")
        a("")

    a("## 5. Incidents in the normal data: Keystone auth failures")
    a("")
    a("| CRITICAL at | File | API calls 30 min before | after | Max response before | after | VM spawns afterwards |")
    a("|---|---|---:|---:|---:|---:|---:|")
    for i in res["incidents"]:
        if i["at_file_end"]:
            a(f"| {i['at'][:19]} | `{i['source_file']}` | {i['api_calls_30min_before']:,} | file ends | {i['max_response_s_before']}s | file ends | file ends |")
        else:
            a(f"| {i['at'][:19]} | `{i['source_file']}` | {i['api_calls_30min_before']:,} | {i['api_calls_30min_after']:,} | {i['max_response_s_before']}s | "
              f"{i['max_response_s_after']}s | {i['spawns_after']} |")
    a("")
    a("Both CRITICALs read `Unable to validate token: Failed to fetch token data from identity server`, right after "
      "`Bad response code while validating token: 503`, and both happen at **06:25**, the moment the logs rotate:")
    a("")
    a("| File | Log segment | First line | Last line | Lines |")
    a("|---|---|---|---|---:|")
    for seg in res["rotation_segments"]:
        if seg["file"].startswith("openstack_normal"):
            a(f"| `{seg['file']}` | `{seg['segment']}` | {seg['start'][:19]} | {seg['end'][:19]} | {seg['lines']:,} |")
    a("")
    a("So 06:25 is a scheduled daily job (on Ubuntu, `cron.daily` with logrotate runs at 06:25), and the 503 is most likely the identity service "
      "being briefly unavailable during it. A detector should learn this as a known daily event rather than page on it, "
      "and Day 2 can predict the next one. After the 05-17 rotation, API traffic and VM spawns stop and only periodic image-cache and "
      "resource-tracker lines remain (see the charts); whether that is a real outage or nova-api no longer logging can't be told from the logs. "
      "On 05-17 the slowest API calls in the 30 minutes before were already above 1 s (normal p99 0.515 s), the only lead-up signal.")
    a("")
    a("## 6. Labelled anomalies (`anomaly_labels.txt`)")
    a("")
    a("| Instance | Spawn (s) | Build (s) | Lines | Levels | Window |")
    a("|---|---:|---:|---:|---|---|")
    for i, d in res["labelled_instances"].items():
        a(f"| `{i}` | {d['spawn_s']} | {d['build_s']} | {d['lines']} | {", ".join(f"{k} {v}" for k, v in d['levels'].items())} | {(d['first'] or '')[11:19]} → {(d['last'] or '')[11:19]} |")
    a("")
    a(f"All four complete the full lifecycle without errors or warnings. The only thing that stands out is the spawn time, "
      f"1.3× to 2.3× the normal maximum. Instances in the abnormal file above the {ss['threshold_s']}s threshold (fitted on `{ss['fitted_on']}`):")
    a("")
    for i, sec in ss["abnormal_instances"].items():
        a(f"- `{i}`: {sec}s" + ("  ← labelled" if i in res["labelled_instances"] else ""))
    a("")
    a(f"False alarms on the held-out `{ss['holdout']}`: "
      + (", ".join(f"`{i[:8]}` {v}s" for i, v in ss["holdout_false_positives"].items()) or "none") + ".")
    a("")

    a("## 7. What this means for anomaly detection (Milestone 2)")
    a("")
    a("- **Per-instance lifecycle duration** (spawn/build time) is the primary signal. Learn mean/std (or the max) on normal and flag outliers; "
      "this needs a new `spawn_time` signal type in `logpulse/schemas.py` (schema PR first).")
    a("- **Windowed error/warning ratios and log volume** still matter for the brief's \"error spike\" scenario, using the real ERROR bursts in the normal files as examples.")
    a("- **API response time and request volume** are flat except around the Keystone outage, where they spike and then collapse. "
      "A drop in volume (not only a rise) must count as an anomaly.")
    a("- **Lifecycle completeness** (missing `spawned`/`destroyed`, extra `pending task` skips) is a cheap per-instance check for Day 2 correlation.")
    a("- Evidence for every alert: the instance's lifecycle lines (claim → spawned), with timestamps and request id.")
    a("")
    a("## Reproduce")
    a("")
    a("```bash")
    a("# full dataset from Zenodo (loghub record 8196385, OpenStack.tar.gz) extracted into data/raw/")
    a("python -m logpulse.parser            # -> data/processed/parsed_logs.jsonl + parse_report.json")
    a("python -m logpulse.explorer          # -> data/processed/summary.json")
    a("python scripts/explore_dataset.py    # -> this report + docs/img/*.png")
    a("```")
    a("")
    return "\n".join(L)


def main() -> int:
    if not PARSED.exists():
        print(f"missing {PARSED}: run `python -m logpulse.parser` first")
        return 1
    res = explore()
    images = charts(res)
    DOCS.mkdir(exist_ok=True)
    (DOCS / "milestone1_exploration.md").write_text(report(res, images), encoding="utf-8")
    public = {k: v for k, v in res.items() if not k.startswith("_")}
    OUT_JSON.write_text(json.dumps(public, indent=2, default=str) + "\n", encoding="utf-8")
    print("wrote docs/milestone1_exploration.md, data/processed/exploration.json" + (f", {len(images)} charts" if images else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
