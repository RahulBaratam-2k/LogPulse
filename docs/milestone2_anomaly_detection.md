# Milestone 2: Anomaly Detection (the Log Analysis Agent)

_Module 1A. Numbers come from `python -m logpulse.run` on the full loghub OpenStack dataset (207,636 records).
Claude's written analysis of the same alerts is in [`milestone2_findings.md`](milestone2_findings.md); the
interactive view is [`dashboard.html`](dashboard.html) (download it and open it in a browser; it works offline)._

## Results in one table

| What | Result |
|---|---|
| Labelled failing VMs (`anomaly_labels.txt`) caught | **4 of 4** (recall 1.0) |
| Spawn alerts on the abnormal file | 5: the 4 labelled VMs plus `d7d68893` (26.69 s, unlabelled), so precision 0.8 |
| Spawn false alarms on held-out `openstack_normal2.log` (1,313 VMs) | **0** |
| Warning before a slow VM finished spawning | 26.2 s, 17.4 s, 6.8 s, 5.0 s for the 4 labelled VMs |
| Alerts in total | 28 (5 abnormal, 23 normal): 8 high, 11 medium, 9 low |
| Recurring noise recognised automatically | 8 image-cache errors tagged `recurring` (lowered to low); the 06:25 Keystone failure tagged `recurring_daily` with its next expected time |
| Runtime, parse to dashboard | about 10 s on a laptop |

## How it works

```
parsed_logs.jsonl ──► fit baseline on openstack_normal1.log ──► detect on all 3 files ──► merge + tag ──► anomalies.json
                                                                                                        metrics.json
                                                                                                        evaluation.json
```

1. **Baseline**, learned on `openstack_normal1.log` only (556 VMs, 76 complete 5-minute windows):

   | Quantity | Normal | Alert when |
   |---|---|---|
   | VM spawn time ("Took N seconds to spawn") | 19.78 s ± 0.74 | above 23.46 s |
   | Time from a VM's first log line to its spawn line | 20.40 s ± 0.96 | still not spawned after 25.21 s (the early warning) |
   | nova-api lines per 5 min | 360 ± 19 | 5σ above or below (a service going quiet counts) |
   | nova-compute lines per 5 min | 316 ± 18 | 5σ above or below |
   | Slowest API request per 5 min | 0.60 s ± 0.08 | above 0.98 s |
   | ERROR / CRITICAL lines | about 0.03 per window | any (the expected count is near zero) |
   | Warning ratio | per service | 5σ above |

   Every threshold is the same rule: **5 standard deviations from the normal1 baseline**. No threshold was tuned on
   `normal2` or on the abnormal file, so `normal2` is an honest held-out test. Standard deviations have floors
   (Poisson √mean for counts) so a quiet baseline cannot produce infinite z-scores.

2. **Detection.** Each signal gives a z-score. A VM alert uses its spawn time; a window alert uses the 5-minute
   window of one service. Windows are built per log file only, so the gaps between the three files are not
   mistaken for outages. Score = 1 − e^(−|z|/5), so z = 5 → 0.63, z = 10 → 0.86; high ≥ 0.85, medium ≥ 0.65.
   CRITICAL lines are always high; a lone slow request is capped at medium.

3. **Early warning.** A VM is flagged as soon as it has been in progress for 25.21 s without spawning, which is
   before nova-compute reports the final spawn time. `detected_at` and `lead_time_s` on each alert record this.

4. **Merge and tag.** Consecutive windows with the same signals become one alert
   (the 05-17 nova-api silence is one 325-minute alert, not 65). An error message seen on 2+ days at the same
   time of day is tagged `recurring_daily`; one seen 3+ times is tagged `recurring` and lowered to low.

5. **Evidence.** Every alert carries up to 5 log lines with `source_file` and `line_no`, so each claim can be
   checked against `data/raw/`. The Claude analyst did that check for the top alerts.

## What it found

**The injected failures are slow VM spawns, and only the spawn-time signal sees them.** The abnormal file has no
ERROR lines, a normal log volume and normal API latency: no window alert fires on it at all. A detector built
only on error spikes would report this file as healthy.

| VM | Spawn time | z | Warned early by | Labelled |
|---|---:|---:|---:|---|
| `a445709b` | 50.72 s | 42.0 | 26.2 s | yes |
| `544fd51c` | 41.81 s | 29.9 | 17.4 s | yes |
| `1643649d` | 31.27 s | 15.6 | 6.8 s | yes |
| `ae651dff` | 29.46 s | 13.1 | 5.0 s | yes |
| `d7d68893` | 26.69 s | 9.4 | 2.3 s | no: same 21:42–21:47 cluster as two labelled VMs |

**Normal spike or real anomaly?** (the brief's question)

- *Expected:* the image-cache error (`_run_image_cache_manager_pass`, 8 times at irregular times) clears by itself
  and nothing else fails around it. The engine tags it `recurring` and lowers it to low.
- *Predictable:* Keystone token validation fails at **06:25 on both days** (503, then CRITICAL), exactly when the
  logs rotate. The engine tags it `recurring_daily` and predicts the next one at 2017-05-18 06:25.
- *Real:* after the 05-17 06:25 failure, nova-api drops to 0–1 lines per 5 min for 325 minutes (normal 360) and
  nova-compute drops to 196 (normal 316); VM creation stops. One incident shows up as four linked alerts, which is
  the input for Day 2's Correlation agent.

**Early signals before the 05-17 failure.** Three slow-request alerts (above 0.98 s) fired 30, 10 and 0 minutes
before the CRITICAL. This is a **weak** signal: the same alert fired 7 more times in the previous 14 hours (from 16:20 on 05-16) with no failure after it.
On 05-16 there was no precursor at all. For the 06:25 failure, the clock is a better predictor than latency.

## Limitations

- Lead times are short (5–26 s) because a normal spawn only takes 20 s. They are real, but too short for a human;
  they suit an automated action (for example, stop scheduling onto that host).
- "Daily" rests on two days of data.
- No CPU or memory data exists in this dataset, so those scenarios are not covered.
- Two alerts (`nova-api-2017-05-16T06:25:00`, `nova-compute-2017-05-16T03:15:00`) are in `openstack_normal1.log`,
  the file the baseline was learned on; they are not held-out results.

## Reproduce

```bash
pip install -e ".[dev]"
python -m logpulse.run                 # parse -> summary -> alerts -> data/processed/dashboard.html
pip install -e ".[agent]"              # optional: Claude analyst (needs a signed-in Claude Code)
python -m logpulse.run --skip-parse --analyst --publish   # also rewrites docs/milestone2_findings.md + docs/dashboard.html
```

Outputs in `data/processed/`: `anomalies.json` (list of `EarlyAnomaly`), `metrics.json` (list of `MetricPoint`),
`baseline.json`, `evaluation.json`, `dashboard.html`.
