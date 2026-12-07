\# LogPulse - Day 1 Checkpoint Notes



> Member 5 (Shreya), Module 1E. Read out loud, keep to one page.



\## Checkpoint prompt



"Show us how you explored the logs, what key patterns you found, and what early signals indicate risk."



\## 1. How the logs were explored



\- Dataset: OpenStack infrastructure logs (loghub 2k sample, `OpenStack\_2k\_log\_structured.csv`)

\- Lines processed: 250 (all from the normal sample; no abnormal file yet)

\- Services covered: nova-api (128 lines), nova-compute (121), nova-scheduler (1)

\- Normal vs. abnormal split: 250 normal, 0 abnormal (full `openstack\_abnormal` file not yet in `data/raw/`)

\- Time range covered: 2017-05-16T00:00:00.008 to 2017-05-16T00:01:53.259 (under 2 minutes)



\## 2. Key patterns found



\- Level mix: 246 INFO, 4 WARNING, 0 ERROR. The sample has no ERROR lines.

\- Noisiest service: nova-compute, which accounts for all 4 WARNING lines.

\- Recurring warning: "Unknown base file: /var/lib/nova/instances/\_base/a489c868..." appears 4 times, all from nova-compute's imagecache.

\- Parser output matches the structured CSV field for field on these lines (checked by Joshith).



\## 3. Early signals indicating risk



\- nova-compute / imagecache WARNING burst (fixture-derived)

&#x20; - Baseline: 1.2 warnings per 5 min (hard-coded, not learned)

&#x20; - Observed: 4 warnings in the 5-minute window starting 00:00:20

&#x20; - Severity: medium, score 0.87

&#x20; - Evidence: 4 real log lines, all with the same unknown base file path, at 00:00:20, 00:01:01, 00:01:45 and 00:01:50



\## What's still a placeholder or mock (say this out loud)



\- The anomaly above is built from a fixed baseline and a score I set by hand. It is not from Joshith's anomaly engine, which is not on `main` yet.

\- The sample covers under 2 minutes of normal traffic, so there is no real abnormal-vs-normal comparison yet.

\- The `test\_abnormal\_slice\_has\_more\_anomalies\_than\_normal\_slice` test is still a skipped stub.



\## One-line takeaway to close with



"Day 1 gives us a working log analysis pipeline with early anomaly detection, and Day 2 correlates these across services and turns them into predictions and recommendations."

