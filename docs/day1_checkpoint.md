# LogPulse - Day 1 Checkpoint Notes

> Member 5 (Shreya), Module 1E. Read out loud, keep to one page.

## Checkpoint prompt

"Show us how you explored the logs, what key patterns you found, and what early signals indicate risk."

## 1. How the logs were explored

- Full dataset: 207,636 records from 3 files (189,202 normal, 18,434 abnormal), 0 malformed. Full numbers and charts are in [`milestone1_exploration.md`](milestone1_exploration.md).
- Test fixtures: the loghub 2k sample (`OpenStack_2k_log_structured.csv`), which is the first 2,000 lines of `openstack_normal1.log`. Our parser gives the same values as the fixture for all 2,000 lines.
- Services in the fixture: nova-api (1,060 lines), nova-compute (933), nova-scheduler (7)
- Fixture time range: 2017-05-16T00:00:00.008 to 2017-05-16T00:14:47.687 (about 15 minutes, three 5-minute windows)

## 2. Key patterns found

- Fixture level mix: 1,969 INFO, 31 WARNING, 0 ERROR. The 2k sample has no ERROR lines.
- Noisiest service: nova-compute, which has all 31 WARNING lines.
- Recurring warning: "Unknown base file: /var/lib/nova/instances/_base/a489c868..." appears 30 times, all from nova-compute's imagecache.
- Full dataset: the labelled anomalies are slow VM spawns (29-51 s against about 20 s normally), not errors. The abnormal file has no ERROR lines.

## 3. Early signals indicating risk

From the early-warning engine on the full dataset (`python -m logpulse.run`; details in
[`milestone2_anomaly_detection.md`](milestone2_anomaly_detection.md), dashboard in `docs/dashboard.html`):

- Slow VM spawns: all 4 labelled VMs flagged (recall 1.0, precision 0.8), 0 false alarms on held-out normal2.
  The alert fires once a VM has been in progress for 25.2 s (normal 20.4 s), up to 26 s before the slow spawn finishes.
  Evidence: `openstack_abnormal.log:16728` "Took 50.72 seconds to spawn the instance".
- Keystone 503 + CRITICAL at 06:25 on both days, tagged `recurring_daily` (log rotation). On 05-17 it is followed by
  nova-api going quiet (0-1 lines per 5 min against 360) for 325 minutes.
- Weak precursor: slow API requests (above 0.98 s) 30, 10 and 0 minutes before the 05-17 failure, but the same
  happened 7 more times in the previous 14 hours with no failure.
- Noise recognised: the image-cache ERROR repeats 8 times and clears by itself, so it is tagged `recurring` and lowered to low.

From the fixture (Day 1 mock, kept for reference):

- nova-compute / imagecache WARNING burst (from the fixture)
  - Baseline: 1.2 warnings per 5 min (hard-coded, not learned)
  - Observed: 11 warnings in the 5-minute window starting 00:00:20 (z = 16.3)
  - Severity: medium, score 0.87
  - Evidence: real log lines with the same unknown base file path, the first five at 00:00:20, 00:01:01, 00:01:45, 00:01:50 and 00:02:25
- Slow VM spawns (full dataset): a spawn-time threshold learned on `normal1` flags all 4 labelled instances in the abnormal file.
- Keystone token validation fails at 06:25 every day, when the logs rotate. This is a scheduled, predictable failure.

## What's still a placeholder or mock (say this out loud)

- The fixture imagecache anomaly above uses a fixed baseline and a hand-set score. The real alerts come from the engine (`logpulse/early_warning/`), now on `main`.
- The fixture is normal traffic only, so the tests don't compare abnormal with normal yet.
- The `test_abnormal_slice_has_more_anomalies_than_normal_slice` test is still a skipped stub.

## One-line takeaway to close with

"Day 1 gives us a working log analysis pipeline with early anomaly detection, and Day 2 correlates these across services and turns them into predictions and recommendations."
