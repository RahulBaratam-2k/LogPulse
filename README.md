# LogPulse
AI-Powered Predictive Incident Intelligence

**Understand the logs. Predict the failure. Prevent the incident.**

A multi-agent system that reads historical OpenStack logs ([loghub](https://github.com/logpai/loghub/tree/master/OpenStack)), detects anomalies, correlates events, predicts failures and recommends actions.

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Data and Day 1 pipeline

Download `OpenStack.tar.gz` from the [loghub Zenodo record](https://zenodo.org/records/8196385) and extract it into `data/raw/` (gitignored). You get `openstack_normal1.log`, `openstack_normal2.log`, `openstack_abnormal.log` and `anomaly_labels.txt`.

```bash
python -m logpulse.parser            # all data/raw/openstack_*.log -> data/processed/parsed_logs.jsonl + parse_report.json
python -m logpulse.explorer          # -> data/processed/summary.json
pip install -e ".[explore]"          # matplotlib, for charts
python scripts/explore_dataset.py    # -> docs/milestone1_exploration.md + docs/img/*.png
```

Milestone 1 findings: [`docs/milestone1_exploration.md`](docs/milestone1_exploration.md).

## Milestone 2: anomaly detection (one command)

```bash
python -m logpulse.run               # parse -> summary -> alerts -> data/processed/dashboard.html (about 10 s)
python -m logpulse.early_warning     # just the engine: anomalies.json, metrics.json, baseline.json, evaluation.json
```

Open `data/processed/dashboard.html` (or the committed [`docs/dashboard.html`](docs/dashboard.html)) in a browser.
Method and results: [`docs/milestone2_anomaly_detection.md`](docs/milestone2_anomaly_detection.md). It catches all 4
labelled failing VMs, with 0 false alarms on held-out normal data.

The Claude analyst reads the alerts, checks their evidence in the raw logs with read-only tools, and writes
[`docs/milestone2_findings.md`](docs/milestone2_findings.md). It uses the Claude Agent SDK, which reuses a signed-in
Claude Code on your machine (no API key). CI never runs it.

```bash
pip install -e ".[agent]"
python -m logpulse.run --skip-parse --analyst --publish
```

To regenerate `tests/fixtures/`, copy `OpenStack_2k_log_structured.csv`
from the loghub OpenStack sample (https://github.com/logpai/loghub/tree/master/OpenStack)
into `data/raw/`, then run `python scripts/make_fixtures.py`.

## Layout

```
logpulse/
  schemas.py        shared contracts: ParsedLog, DatasetSummary, EarlyAnomaly, MetricPoint
  io.py             read/write helpers for .jsonl / .json
  parser/           1B  Abijeeth  raw logs -> parsed_logs.jsonl
  explorer/         1C  Rahul     parsed logs -> summary.json
  early_warning/    1A  Joshith   parsed logs -> anomalies.json + metrics.json + evaluation.json
  agents/           analyst.py (Claude, Milestone 2); Day 2: correlation, prediction, advisor
  dashboard.py      self-contained HTML dashboard (python -m logpulse.dashboard)
  run.py            the whole pipeline (python -m logpulse.run)
frontend/           1D  Suhas     dashboard
tests/              1E  Shreya    fixtures + tests
  fixtures/         sample_parsed_logs.jsonl, sample_summary.json, sample_anomalies.json
schemas/            JSON Schema files generated from schemas.py (for the frontend)
scripts/            export_schemas.py
data/raw/           loghub input (not committed)
data/processed/     pipeline outputs (not committed)
docs/               checkpoint notes
```

## Data flow (Day 1)

```
data/raw/*.log --1B--> parsed_logs.jsonl --1C--> summary.json   --\
                                         --1A--> anomalies.json ---> 1D dashboard
                                                 metrics.json   --/
```

## Changing a schema

The models reject fields they don't define, so a typo like `servce` fails at once. The flip side: **a new field must be added to `schemas.py` first** (in a small PR) before any module writes it, or that module's output will not load.

1. Edit `logpulse/schemas.py`.
2. Run `python scripts/export_schemas.py`.
3. Update the fixtures in `tests/fixtures/` if needed.
4. Run `pytest` (it fails if `schemas/` is out of date).

Field notes for the OpenStack data:

- `service` comes from the file-name prefix on each line (`nova-api`, `nova-compute`, `nova-scheduler`); `component` is the logger name after the level (`nova.compute.manager`).
- `instance_id` is the UUID in `[instance: <uuid>]`. Loghub's `anomaly_labels.txt` lists failed instances by this id, so it is how we check our detections.
- `http_*` and `response_time_s` come from `nova-api` wsgi request lines (`status: 200 len: 1893 time: 0.247`). There is no CPU or memory data in this dataset.
- `dataset_split` is `normal` or `abnormal`, from the source file. Baselines are learned on `normal`.
