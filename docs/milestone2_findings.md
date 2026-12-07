# Milestone 2: findings from the Log Analysis Agent

_Written by Claude (claude-opus-5-5) through the Claude Agent SDK on 2026-12-07 16:59, from the 28 alerts in `data/processed/anomalies.json`. The detection and every number come from the statistical engine (`python -m logpulse.early_warning`); the agent read the outputs, checked evidence in the raw logs with read-only tools (27 turns), and wrote this text._

## Headline

- **The worst incident is an identity (keystone) failure, not a nova fault.** At 2017-05-17 06:25:03 nova-api could not validate a token. Keystone returned 503 and the client's request failed with 503. After that, the main client tenant sent no more requests to nova-api, and nova-api stayed nearly silent for 325 min (`nova-api-2017-05-17T06:25:00`, `nova-api-2017-05-17T06:30:00`).
- **The same 503 + CRITICAL pair also happened the day before at the same time** (2017-05-16 06:25:02, `nova-api-2017-05-16T06:25:00`). The engine tags it `recurring_daily`. I treat it as a real, repeating risk, not as noise.
- **The slow-spawn detector found all 4 VMs that loghub labels as anomalous.** Recall is 1.0 and precision is 0.8; the one extra alert, `d7d68893`, is unlabelled and borderline. It raised no spawn false alarms on held-out normal data. It fires 5.0–26.2 s before nova logs the spawn time, so it is faster detection, not prediction.
- **8 of the 28 alerts are one harmless repeating error** (`_run_image_cache_manager_pass`). It clears by itself.
- **The 11 slow-API (`response_time`) alerts are weak signals.** They fire often on normal data and rarely come before a failure.

## Top risks

| Rank | anomaly_id | What happened | Severity | Evidence | Real risk or expected noise |
|---|---|---|---|---|---|
| 1 | `nova-api-2017-05-17T06:25:00` | Keystone returned 503, so the token could not be validated (CRITICAL) and the client got a 503. Slowest request was 4.16 s against a normal 0.60 s. nova-api logged 39 lines in this 5-minute window against a normal 360. | high | `data/raw/openstack_normal2.log:123316`, `:123318`, `:123319`, `:123343` | **Real risk.** It is tagged `recurring_daily`, but a failed auth request is still an outage symptom. |
| 2 | `nova-api-2017-05-17T06:30:00` | nova-api went quiet: 0–1 lines per 5 min against a normal 360, for 325 min. Only a poller that runs every 10 min remains. | high | `openstack_normal2.log:123759`, `:124166` | **Real risk** (most likely a result of #1, see below) |
| 3 | `nova-compute-spawn-a445709b-6ad0-40ec-8860-bec60b6ca0c2` | VM took 50.72 s to spawn against a normal 19.78 s (z = 42.0) | high | `openstack_abnormal.log:16633`, `:16728` | **Real** (labelled by loghub) |
| 4 | `nova-compute-spawn-544fd51c-4edc-4780-baae-ba1d80a0acfc` | Spawn took 41.81 s (z = 29.9) | high | `openstack_abnormal.log:11901`, `:11980` | **Real** (labelled) |
| 5 | `nova-compute-spawn-1643649d-2f42-4303-bfcd-7798baec19f9` | Spawn took 31.27 s (z = 15.6) | high | `openstack_abnormal.log:17234` | **Real** (labelled) |
| 6 | `nova-compute-spawn-ae651dff-c7ad-43d6-ac96-bbcd820ccca8` | Spawn took 29.46 s (z = 13.1) | high | `openstack_abnormal.log:12086` | **Real** (labelled) |
| 7 | `nova-api-2017-05-16T06:25:00` | Same keystone 503 + CRITICAL, one day earlier, also at 06:25 | high | `openstack_normal1.log:52309`, `:52311`, `:52312` | **Real risk.** It is what makes the failure a daily pattern. |
| 8 | `nova-compute-2017-05-16T16:30:00` (+7 siblings) | ERROR in `_run_image_cache_manager_pass`: `qemu-img info` failed on one VM's disk | low | `openstack_normal2.log:10142`, `:10160` | **Expected noise** (`recurring`, clears by itself) |

## Normal spike or real anomaly?

**Expected / recurring noise**

- **Image-cache error, 8 alerts.** The alerts are `nova-compute-2017-05-16T03:15:00`, `…16:30:00`, `…17:40:00`, `…19:30:00`, `…20:30:00`, `…22:15:00`, `…2017-05-17T00:15:00` and `…05:20:00`. All are tagged `recurring` and all are low severity.
  - summary.json counts this message 8 times. I found 1 in normal1 and 7 in normal2.
  - The traceback ends in `InvalidDiskInfo`: `qemu-img failed to execute on /var/lib/nova/instances/<id>/disk` (`openstack_normal2.log:10160`).
  - In the two cases I traced, the disk belonged to a VM still being built:
    - `16797a0f` was claimed at 03:19:16.023 (`openstack_normal1.log:27100`); the error came at 03:19:45.356 (`:27197`).
    - `daf38630` was claimed at 16:30:05.941 (`openstack_normal2.log:10058`); the error came at 16:30:35.360 (`:10142`).
  - So it looks like the periodic cache pass ran into a disk that was still being built. No user-facing effect is visible.
- **Slow-API alerts on normal data (11 `response_time` alerts).**
  - Observed worst requests were 0.99–1.87 s against a baseline of 0.60 ± 0.076 s, on `POST /servers`, `GET /servers/detail` and metadata calls.
  - All of the evidence lines show success codes: 200, 202 or 204.
  - The baseline was fit on only 76 five-minute windows from one file (`openstack_normal1.log`, 2017-05-16 00:00–06:25). These alerts probably reflect that narrow baseline more than real trouble. They are not tagged recurring, but they behave like noise.

**Real anomalies**

- **The keystone 503 at 06:25, both days.** Being `recurring_daily` makes it predictable, not harmless.
  - On 05-17 the failed request got a 503 (`openstack_normal2.log:123319`). After that, tenant `54fadb412c4e40cdbaed9335e4c35a9e` has 0 nova-api lines between 07:00 and 11:59; before the failure that tenant made most of the client traffic.
  - On 05-16, the 503 at `openstack_normal1.log:52312` is the last line of the file, so we cannot see whether it recovered.
  - The "recurring daily" claim rests on only 2 occurrences.
- **The quiet periods that followed.**
  - `nova-api-2017-05-17T06:30:00` and `nova-api-2017-05-17T11:55:00`: nova-api dropped to 0–2 lines per 5 min.
  - `nova-compute-2017-05-17T06:25:00`: nova-compute dropped to 196–206 lines per 5 min against a normal 316, for 335 min. Its periodic tasks kept running, but no new VM builds are visible.
  - These are real unless the test workload was deliberately stopped. The logs cannot tell us which.
- **The 4 labelled slow spawns** (ranks 3–6).
- **`nova-compute-spawn-d7d68893-…` (26.69 s, medium) is a borderline case.** It is above the 23.46 s alert line but not in `anomaly_labels.txt`. It happened in the middle of the 21:42–21:47 burst, between labelled VMs `a445709b` and `1643649d`. Either it was hit by the same fault but not labelled, or it is the detector's one false positive (precision 0.8).

## Early warning signals

- **Slow spawns.**
  - The alert fires once a build has run past 25.21 s from its claim, without waiting for the final "Took X seconds" line.
  - Lead times for the labelled VMs were 17.4 s (`544fd51c`), 5.0 s (`ae651dff`), 26.2 s (`a445709b`) and 6.8 s (`1643649d`).
  - This only catches the same spawn earlier. Nothing warned before the first slow spawn.
  - The only possible pattern: slow spawns came in two bursts (21:07–21:09 and 21:42–21:47). A slow spawn may hint that the next one will be slow too.
- **Keystone 503 on 2017-05-17 06:25.** evaluation.json lists 3 `response_time` alerts in the hour before:
  - `nova-api-2017-05-17T05:50:00`, 30.1 min before.
  - `nova-api-2017-05-17T06:10:00`, 10.1 min before.
  - `nova-api-2017-05-17T06:20:00`, 0.1 min before. Its window closed 3 s before the failure, so it gives almost no warning.
  - **This signal is weak.** Five similar alerts between 01:00 and 03:30 the same night had no CRITICAL after them.
- **Keystone 503 on 2017-05-16 06:25.** No alerts in the hour before (`alerts_in_hour_before: []`). That run had only about 6 h of data before it, and the data is in-sample.
- **The strongest signal is the clock.** Both failures came at 06:25:02–06:25:03. The engine predicts the next one at 2017-05-18 06:25. That is based on only two points and cannot be checked, because the data ends at 2017-05-17 12:02:35.
- **The quiet alerts are symptoms, not warnings.** `nova-api-2017-05-17T06:30:00` fired at 06:35, about 10 min after the failure.

## What I checked

- **`544fd51c`.** `openstack_abnormal.log:11901` (claim at 21:07:37.102) and `:11980` ("Took 41.81 seconds to spawn"). These match the alert. The claim time + 25.21 s equals `detected_at` 21:08:02.3, which confirms how the 17.4 s lead is computed.
- **`a445709b`.** `openstack_abnormal.log:16633` (claim at 21:42:42.319) and `:16728` ("Took 50.72 seconds"). Both match.
- **`d7d68893`.** `openstack_abnormal.log:16875` and `:16935` ("Took 26.69 seconds"). Both match. I also confirmed this ID is not in `data/raw/anomaly_labels.txt`, which lists exactly the other 4 IDs.
- **Keystone failure on 05-17.** `openstack_normal2.log:123316` (ERROR 503), `:123317` (WARNING Identity response), `:123318` (CRITICAL) and `:123319` (client request returned `status: 503`). All match. The 4.16 s request at `:123343` is a different tenant's poller, so the slow request is not the failed one.
- **Keystone failure on 05-16.** `openstack_normal1.log:52309` and `:52311` match. **Not mentioned by the engine:** `:52312` is the last line of normal1. The baseline file ends at this failure, so "followed_by: []" for that day means we have no data, not that it recovered.
- **nova-api quiet period.** 60 nova-api lines between 07:00 and 11:59 on 05-17, against 8,610 between 04:00 and 05:59. Zero lines from tenant `54fadb412…` after 06:25:03. This is consistent with the alert.
- **Image-cache error.** The message appears 7 times in normal2 and once in normal1 (summary.json total: 8). The traceback is `InvalidDiskInfo` from `qemu-img info` (`openstack_normal2.log:10160`, `openstack_normal1.log:27197`).
- **Not checked line by line:** `1643649d` and `ae651dff` (cited from anomalies.json only), and the evidence for the overnight `response_time` alerts.
- **A mismatch to know about.** The baseline was fit on `openstack_normal1.log`, which contains the 05-16 keystone failure and one image-cache error. Both messages are in `known_error_messages`, and the two alerts from that file are in-sample.

## Hand-off to Day 2

1. **Linked chain (high confidence).**
   - The keystone 503 (`nova-api-2017-05-17T06:25:00`) led to the main client tenant's traffic stopping.
   - That shows up as `nova-api-2017-05-17T06:30:00`, `nova-compute-2017-05-17T06:25:00` and `nova-api-2017-05-17T11:55:00`.
   - Correlation agent: join these on tenant ID (`54fadb412…`), and check that the nova-compute drop matches the end of new VM builds.
2. **Daily identity event (medium confidence).**
   - The 06:25 timing on both days suggests something scheduled on the identity side, such as token expiry or a cron job.
   - There are no keystone logs in this dataset, so this cannot be confirmed here.
   - Prediction agent: forecast the next 503 at 2017-05-18 06:25, and say that it cannot be checked against this data.
3. **Image-cache error ↔ builds in progress (medium confidence).** In 2 of 8 cases, the failing disk belonged to a VM claimed about 29–30 s earlier. Check the other 6. If the pattern holds, predict this error whenever the cache pass overlaps a build, and mute it.
4. **Slow-spawn bursts (low–medium confidence).**
   - `544fd51c` → `ae651dff`, about 1 min apart.
   - `a445709b` → `d7d68893` → `1643649d`, within about 4 min.
   - Test whether one slow spawn predicts that the next one within N minutes will be slow too. Decide whether `d7d68893` belongs to the injected fault.
5. **Slow-API alerts (low confidence as a precursor).** Check whether the 11 `response_time` alerts track request load, `POST /servers` or `DELETE` bursts. Refit the baseline on more hours before using them as a predictor of keystone failures.
