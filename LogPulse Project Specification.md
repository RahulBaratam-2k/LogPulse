# LogPulse – AI-Powered Predictive Incident Intelligence

**Understand the Logs. Predict the Failure. Prevent the Incident.**  
*Build an AI-agent system that turns historical logs into predictive reliability insights.*

---

## Core Capabilities

1. **Analyse Logs**  
2. **Detect Anomalies**  
3. **Correlate Events**  
4. **Predict Failures**  
5. **Recommend Actions**

---

## Problem Statement & Overview

### Problem Statement

Build an AI agent or a system of collaborating agents that analyses historical application and infrastructure log data to **identify abnormal behaviour**, **detect emerging issues**, and **predict potential system failures** before they occur.

### Explanation in Detail

* Modern applications generate massive logs with events, errors, and performance signals.  
* Engineers usually investigate logs after an issue.  
* It is challenging to find patterns and understand relationships across services.  
* Build an AI-powered system that understands log patterns, detects anomalies, correlates events, predicts failures, and recommends preventive actions.

### What a Team's Solution Should Do

1. **Understand Logs** $\rightarrow$ 2\. **Detect Anomalies** $\rightarrow$ 3\. **Correlate Events** $\rightarrow$ 4\. **Predict Failures** $\rightarrow$ 5\. **Recommend Actions**

---

## Important Guidelines

*Build Responsibly. Experiment Safely. Create Impact.*

### Examples of Scenarios to Analyse

* Increasing errors before a failure  
* CPU / memory consumption rising before degradation  
* Multiple service errors (root cause in one service)  
* Spike in response time before outage  
* Distinguish normal spikes vs real anomalies

### Sample Dataset Guidelines

* Application and infrastructure logs (e.g., HDFS, BGL, OpenStack)  
* Include normal and abnormal operating periods  
* Timestamps, service/component identifiers, error and warning events  
* CPU, memory and performance metrics (if available)  
* At least one known failure scenario (for validation)

### Out of Scope

* Building a full monitoring platform (e.g., Dynatrace, Grafana integration)  
* Live integration with production systems  
* Complex infrastructure setup (Kubernetes, multi-cluster)  
* Any activity that impacts other teams or shared infrastructure

---

Dataset : https\://github.com/logpai/loghub/tree/master/OpenStack

## Implementation Plan

### Day 1: Build the System's Eyes

*Explore the logs, understand the system behaviour, and detect early signals of potential issues.*

#### Workflow Steps

1. **Ingest & Explore Log Data**  
   * Load the provided log dataset (application \+ infrastructure)  
   * Explore log formats and schema (e.g., JSON, text, structured)  
   * Understand log sources, services and time range  
2. **Parse & Structure Logs**  
   * Clean and normalize logs (remove noise, unify fields)  
   * Extract key attributes (timestamp, service, level, error code, message, resource)  
   * Convert into a queryable structured format (e.g., CSV / Parquet / Index)  
3. **Discover Key Events & Metrics**  
   * Identify important events (errors, warnings, restarts, slow requests, timeouts)  
   * Compute baseline metrics (log volume, error rate, response time, CPU/Memory if available)  
   * Visualize initial trends and patterns  
4. **Detect Early Anomalies**  
   * Build a basic anomaly detection (e.g., threshold / statistical / ML-based)  
   * Detect unusual error spikes, response time increase or resource usage anomalies  
   * Highlight early warning signals with evidence (log snippets, metrics, time window)  
5. **Summarize & Share Insights**  
   * Summarize key findings from the log analysis  
   * List top anomalies and affected services/components  
   * Prepare insights to feed into Day 2 (correlation & prediction)

#### Day 1 Milestones

* **Milestone 1 (Setup & Exploration):**  
  * Load and explore the dataset  
  * Understand log format and structure  
  * Identify key services, events and metrics  
* **Milestone 2 (Anomaly Detection):**  
  * Build the Log Analysis Agent  
  * Detect unusual patterns and error spikes  
  * Identify early warning signals with evidence

#### Day 1 Checkpoint & Outcome

* **Checkpoint:** *"Show us how you explored the logs, what key patterns you found, and what early signals indicate risk."*  
* **Expected Outcome:** Logs Ingested $\rightarrow$ Structured Log Data $\rightarrow$ Key Metrics & Trends $\rightarrow$ Early Anomalies $\rightarrow$ Findings & Evidence  
* **Key Takeaway:** Day 1 delivers a working log analysis pipeline with key insights and early detection, which will be extended for correlation and prediction on Day 2\.

---

### Day 2: Build the System's Brain & Advisor

*Correlate, predict and recommend to complete the end-to-end solution.*

#### Workflow Steps

1. **Correlate & Enrich Events**  
   * Correlate related log events across services and time  
   * Enrich with context (service, environment, version, dependency)  
   * Build an event timeline  
2. **Predict Incidents & Failures**  
   * Use ML / AI models to predict potential incidents or failures  
   * Identify risk patterns (e.g., error spike, resource saturation, increasing latency)  
   * Score and prioritize risks (e.g., High / Medium / Low)  
3. **Generate Actionable Recommendations**  
   * Create remediation recommendations for predicted or ongoing issues  
   * Suggest next best actions (e.g., restart service, scale up, clear queue)  
   * Provide confidence and impact (e.g., expected recovery time)  
4. **Build the Advisor Agent**  
   * Build an AI Advisor Agent (LLM / rules / tools)  
   * Answer natural language queries (e.g., *"Why is CPU high?"*, *"What should I do?"*)  
   * Explain the root cause using evidence from logs, metrics and predictions  
5. **End-to-End Demonstration**  
   * Integrate all components into a unified workflow  
   * Demonstrate correlation, prediction and recommended actions  
   * Present a simple dashboard with insights (events, risk, actions)

#### Day 2 Milestones

* **Milestone 3 (Predict & Recommend):**  
  * Build Correlation and Prediction Agents  
  * Predict potential incidents or service failures  
  * Generate actionable and explainable recommendations  
* **End-to-End Demonstration:**  
  * Show the complete multi-agent workflow  
  * Display detected anomalies, predicted incident and risk  
  * Explain the evidence and recommended actions  
  * Present a simple and intuitive dashboard

#### Day 2 Checkpoint & Outcome

* **Checkpoint:** *"Show the end-to-end working solution that correlates, predicts and recommends with clear evidence."*  
* **Expected Outcome:** Event Correlation $\rightarrow$ Incident Prediction $\rightarrow$ Actionable Recommendations $\rightarrow$ Advisor Agent (NLP) $\rightarrow$ End-to-End Demo  
* **Key Takeaway:** A working AI-powered log intelligence solution that can correlate events, predict failures and recommend actions, with an end-to-end demonstration.

---

## Stretch Goals & Expected Deliverables

### Expected Deliverables

- [ ] **Working prototype** (Web or Docker)  
- [ ] **Multi-agent implementation** (at least 3–5 agents)  
- [ ] **Dashboard or UI showing insights** (events, predictions, risks)  
- [ ] **Prediction result with explanation** (why & what next)  
- [ ] **Short presentation** ($\leq 5$ minutes)

### Stretch Goals (Optional)

- [ ] **Root cause analysis** with evidence graph  
- [ ] **Trend forecasting** (time to failure)  
- [ ] **Natural language query** (*"What's with your logs?"*)  
- [ ] **Interactive dashboard** with service health & risk  
- [ ] **Use of LLM/Agentic frameworks** (LangGraph / CrewAI / etc.)  
- [ ] &nbsp;

### **Day 1 Parallel Modules (Zero-Wait Split)**

* **Module 1A (Joshith): Windowed Baseline & Early-Warning Signal Engine**  
  * **Input it consumes:** ParsedLog records (uses a sample parsed\_logs.jsonl fixture first, then real Member 2 output).  
  * **Output it produces:** EarlyAnomaly alerts with rolling baseline stats, window context, and supporting log snippets.  
  * **Work:** Build stateful sliding/tumbling windows, rolling baselines (log rate, error/warning ratios, service bursts), and multi-signal anomaly scoring using Claude Code.  
* **Module 1B (Abijeeth): OpenStack Log Parser & Normalizer**  
  * **Input it consumes:** Raw OpenStack normal and abnormal log files.  
  * **Output it produces:** ParsedLog records (timestamp, service, level, pid/request\_id, message).  
  * **Work:** Parse lines, handle noisy/malformed rows, and output clean structured records matching the shared schema.  
* **Module 1C (Rahul): Log Explorer & Summary Stats**  
  * **Input it consumes:** ParsedLog records (uses sample parsed\_logs.jsonl first, then real Member 2 output).  
  * **Output it produces:** DatasetSummary JSON (top services, log-level counts, time range, top error messages).  
  * **Work:** Write a clean summary/query helper script so the team has instant visibility into what's in the logs.  
* **Module 1D (Suhas): Day 1 Anomaly & Trend UI View**  
  * **Input it consumes:** Sample metrics.json \+ anomalies.json fixtures first, then live outputs from Modules 1A and 1C.  
  * **Output it produces:** Frontend view showing log/error trends over time, anomaly markers, and top affected services.  
  * **Work:** Build the UI components against static mock JSONs right away so layout and charts are ready before backend PRs merge.  
* **Module 1E (Shreya): Sample Fixtures, Validation Tests & Checkpoint Notes**  
  * **Input it consumes:** Raw log slices \+ schema definitions \+ PR outputs.  
  * **Output it produces:** tests/fixtures/\*.json mock files, unit/smoke tests, and Day 1 Checkpoint summary notes.  
  * **Work:** Create realistic sample fixtures early so Members 1A, 1C, and 1D can code in parallel, test edge cases on PRs, and prep the Day 1 Checkpoint (*key patterns found and early risk signals*).

### **How Parallel Execution Runs (No Blocking)**

1. **Minute 0–20 (PR \#1 — Joshith):** Merge the shared Day 1 schemas (ParsedLog, DatasetSummary, EarlyAnomaly) and folder structure onto main.  
2. **Minute 20–40 (PR \#2 — Member 5):** Merge small mock JSON fixtures (sample\_parsed\_logs.jsonl, sample\_summary.json, sample\_anomalies.json) onto main.  
3. **Parallel Sprint (Everyone at Once):**  
   1. **Abhijeet** parses real OpenStack logs (feat/openstack-parser).  
   2. **Rahul** builds summary stats against the mock fixture (feat/log-summary).  
   3. **Suhas** builds charts/tables against the mock fixture (feat/day1-dashboard).  
   4. **Shreya** writes validation tests (feat/day1-tests).  
   5. **You** build the multi-window baseline & early-warning engine with Claude Code against the mock fixture (feat/early-warning-engine).  
4. **Swap & Checkpoint:** Merge Member 2's parser PR first, then merge **1A**, **1C**, **1D**, and **1E** as their PRs pass review, swap mocks for real outputs, and deliver the **Day 1 Checkpoint**.

### **Status (Day 1): what everyone needs to know**

**Merged on main:** PR #1 shared schemas + layout (Joshith), PR #2 OpenStack parser (Abijeeth), PR #3 fixtures + Day 1 tests (Shreya), PR #4 spec + CI, PR #5 log explorer (Rahul), PR #6 Milestone 1: full-dataset parsing + exploration report (Joshith). Every PR runs `pytest` automatically on GitHub.

**Milestone 2 is done** (PR #10 schemas, then the early-warning engine PR). `python -m logpulse.run` runs everything and writes `data/processed/dashboard.html`. Results: `docs/milestone2_anomaly_detection.md`; Claude's write-up: `docs/milestone2_findings.md`. Headlines: all 4 labelled VMs caught by spawn time (recall 1.0, precision 0.8), 0 false alarms on held-out normal2, warnings up to 26 s before a slow spawn finishes; recurring errors are tagged instead of paged.

**Milestone 1 is done.** Findings: `docs/milestone1_exploration.md`. Headlines: the labelled anomalies are **slow VM spawns** (29–51 s vs ~20 s normal), not errors; the abnormal file has no ERROR lines; Keystone fails at **06:25 daily** (log rotation).

**Setup (once):** `git pull` on main, then `pip install -e ".[dev]"` and `pytest`.

**Where your code goes**
- Joshith (1A): `logpulse/early_warning/` → `data/processed/anomalies.json` + `metrics.json`
- Abijeeth (1B): `logpulse/parser/` → `data/processed/parsed_logs.jsonl`
- Rahul (1C): `logpulse/explorer/` → `data/processed/summary.json`
- Suhas (1D): `frontend/`, reads summary/anomalies/metrics (mocks in `tests/fixtures/`, JSON Schemas in `schemas/`)
- Shreya (1E): `tests/fixtures/` + `tests/`, and `docs/day1_checkpoint.md`

**Shared formats** live in `logpulse/schemas.py`: `ParsedLog`, `DatasetSummary`, `EarlyAnomaly`, and `MetricPoint` (for the trend charts, `metrics.json`). Use `logpulse/io.py` (`read_jsonl`, `write_jsonl`, `read_json`, `read_json_list`, `write_json`) to read and write files.

**Rules**
1. Unknown fields are rejected. To add a field: edit `schemas.py` in a small PR first, run `python scripts/export_schemas.py`, then use it.
2. Raw logs go in `data/raw/`, outputs in `data/processed/`. Neither is committed.
3. Branch from main, open a PR, CI must pass, Shreya smoke-tests before merge.

**Dataset notes**
- `service` = file prefix (nova-api / nova-compute / nova-scheduler); `component` = logger name.
- `instance_id` = UUID in `[instance: ...]`. `anomaly_labels.txt` lists failed instances by this id, so we validate against it.
- `response_time_s` comes from nova-api request lines (`time: 0.247`). There is **no CPU/memory data**: don't demo that scenario.
- Baselines are learned on the `normal` files and applied to `abnormal` (different time periods).
- loghub's GitHub folder only has the 2k-line sample. Get the full files from https://zenodo.org/records/8196385 (`OpenStack.tar.gz`), extract into `data/raw/`, then run `python -m logpulse.parser` (all files → one `parsed_logs.jsonl`).

**Open follow-ups**
- ~~Abijeeth: multi-file parsing, `dataset_split` from file name, unknown levels~~ **done in PR #6** (plus a traceback-line fix). Don't redo it.
- Rahul: in the explorer, fall back to WARNING messages when there are no errors; read the malformed count from `data/processed/parse_report.json`.
- Shreya: edge-case tests on the real parser; add abnormal/ERROR fixtures spanning several time windows.
- ~~Joshith: early-warning engine (1A) with a `spawn_time` signal (schema PR first) + one command `python -m logpulse.run`~~ **done** (plus a Claude analyst and a dashboard).
- Suhas: dashboard against `tests/fixtures/*`; the charts in `docs/img/` show what the real trends look like. Real outputs are now in `data/processed/` (`anomalies.json`, `metrics.json`). In `metrics.json`, `service: null` rows are the all-services total, so don't add them to the per-service rows. `docs/dashboard.html` is a reference view.

**Decide before Day 2:** plain Python agents vs LangGraph. The Milestone 2 analyst already uses Claude through the Claude Agent SDK (`logpulse/agents/analyst.py`), which is a natural base for the Advisor agent.

&nbsp;

**Shreya**

**Member 5** is the **Unblocker, Quality Gatekeeper, and Checkpoint Storyteller** for Day 1\. Their job is to make sure the rest of the team doesn't sit idle waiting for data, catch broken edge cases before PRs merge, and package your Day 1 findings for the checkpoint review.

### **Step-by-Step Tasks for Member 5**

1. **Task 1 — Create Sample Fixtures First (First 30–40 Minutes)**  
   1. Take 20–30 real lines from openstack\_normal and openstack\_abnormal logs and manually convert them into three small JSON/JSONL files matching your PR \#1 schemas:  
      1. tests/fixtures/sample\_parsed\_logs.jsonl (unblocks you and Member 3 immediately)  
      2. tests/fixtures/sample\_summary.json (unblocks Member 4's UI charts)  
      3. tests/fixtures/sample\_anomalies.json (unblocks Member 4's anomaly view)  
   2. Open **PR \#2** right away so everyone pulls these fixtures and codes in parallel.  
2. **Task 2 — Write Simple Validation & Edge-Case Tests (tests/test\_day1.py)**  
   1. Write a lightweight pytest file that checks every PR's output against your agreed rules:  
      1. **Schema check:** Required keys (timestamp, service, level, message) exist and aren't null.  
      2. **Edge cases:** Handles blank/corrupted log lines without crashing, handles multi-line stack traces, and handles empty time windows cleanly.  
      3. **Normal vs. Abnormal sanity check:** Confirms the pipeline flags higher anomaly/error counts on the abnormal slice than on the normal slice.  
3. **Task 3 — PR Smoke-Test Gate**  
   1. Whenever Member 2, 3, or 4 opens a PR, Member 5 pulls their branch, runs the test script against both the mock fixtures and real OpenStack slices, and comments **"Tested & Passing"** (or flags what broke) before you merge it.  
4. **Task 4 — Prepare Day 1 Checkpoint Notes (docs/day1\_checkpoint.md)**  
   1. Collect the real outputs from Member 3's summary script and your anomaly engine, then write a concise 1-page summary covering the exact prompt from the slide:  
      1. **How logs were explored** (dataset size, services covered, normal vs. abnormal split)  
      2. **Key patterns found** (top failing services, recurring error messages, baseline vs. spike rates)  
      3. **Early signals indicating risk** (which spikes/patterns precede failures, backed by 2–3 actual log lines).

### **What Member 5 Does Not Need to Do**

* No parser regex engineering (Member 2 owns that).  
* No statistical/ML anomaly algorithms (you own that).  
* No frontend/UI styling (Member 4 owns that).

This keeps Member 5's work completely code-light, high-impact, and easy to execute while removing bottlenecks for everyone else.

&nbsp;