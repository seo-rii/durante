# Can a full work measurement always identify the native verdict?

The [installed comparison](JUDGE_GRID.md#all-75-problems) asks what
the current conversion predicts. Here the decision rule can see
every native answer first and choose its answer independently for
each distinct observation and deadline. Even this rule has to give
the same answer twice when its inputs agree.

## All original input limits

For each of 2,220 inputs with a build, use four installed v15r1
measurements and eight original limits. Preserve both measurements
on each CPU in order. Each native decision uses the four
held-out votes on that input. Exclude 513 mixed decisions. This
leaves 17,247 input limits and 68,988 predictions.

Group by the **complete** `work_measurement` object and the
deadline. Ignore JSON key order. Include every observation once.
In a group with three passes and two timeouts at least two answers
must be wrong. Sum this smaller count over all groups. The JSON
report includes the inputs, multiplicities and a digest to identify
each conflicting measurement. Equality uses the full object.

Also require a single time per measurement across deadlines. Start
with a time that passes every limit, then move it above each distinct
deadline in turn. All observations at the same limit change together.
Keep the smallest number of errors for that value. This permits a
different conversion for every distinct measurement and does not
require that larger counters imply a longer time.

| Observation | Distinct values on settled inputs | Conflicting groups | Minimum errors with deadline | Minimum errors with one time | First run minimum on CPUs 0 and 2 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Complete measurement | 5,877 | 7 | 13 | 13 | 2 and 2 |
| Raw time | 5,863 | 7 | 14 | 14 | 3 and 3 |
| Worker time | 5,866 | 7 | 13 | 13 | 2 and 2 |

These are lower bounds on the recorded observations. They cannot
predict the accuracy of a new model on new programs. The
[submission bound](JUDGE_GRID.md#all-75-problems) uses a different
unit and a nondecreasing conversion of a single scalar. A timeout on
another input can decide a submission.

## Plan before repeating the native decisions

All seven groups with contradictory native votes at the same full
measurement and deadline involve two problems. Three groups on
Clang fraction division at 4 ms force at least three wrong readings.
Four [key layout groups](KEYSLOTS.md#same-report-different-verdict)
at 16 ms force ten. The nine affected input limits include one
pair where **all eight measurements agree**. On `gcc-split/32768`
the dense input passed and the spread input timed out.

Freeze these [conflicts and deadlines](trial_report_recheck.py)
before rerunning the worker. Repeat **all** four builds and original
inputs on both problems at the conflicting limit and at 256 ms.
This covers 48 fraction inputs and 40 key layout inputs. Check
the exact executable and streams, both original request hashes per
input, and all 1,056 native launches on CPUs 0 and 2. Keep the
installed measurements unchanged. Use the final two of three votes
on each CPU from each recording. Report the original, second and
pooled decisions separately. A mixed result in either recording
cannot confirm an earlier disagreement.

## Which disagreements repeated?

**One group remained after eight held-out native votes per input.**
It was the [same pair](KEYSLOTS.md#same-report-different-verdict)
of 32,768-key inputs. The installed worker estimated 5.995 ms in
every measurement on both inputs. At 16 ms the dense version
passed every held-out vote in both recordings. The spread version
timed out every time.

| Native evidence on the 88 inputs | Settled input limits | Mixed | Conflicting groups | Minimum wrong observations | First run minimum on CPUs 0 and 2 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original four votes | 169 | 7 | 7 | 13 | 2 and 2 |
| Second four votes | 169 | 7 | 5 | 13 | 3 and 3 |
| All eight votes | 157 | 19 | 1 | 4 | 1 and 1 |

The second recording produced a different set of five conflicts.
Both nearby-fraction inputs passed on the second run after timing
out on the first. The two dense 131,072-key inputs had mixed votes
on the second run. The count of thirteen in each recording alone
would hide those changes.

Controls are separate launches at 256 ms. All 88 inputs completed.
The median ratio of second to first mean time was 0.992 and the
largest change in either direction was a factor of 1.74. Use the
actual deadline votes for the comparison. The original fraction
votes use the historical worker. The repeat uses the pinned v15r1
worker for both problems on this shared host. These observations
do not isolate a cause for the timing variation.

The counts here describe a selection made after seeing the
original answers. The surviving collision rules out an exact
deterministic decision on every recorded input from only a work
measurement and deadline. It does not imply that an entire
submission would be misjudged.

## Replay

Run these commands at the repository root. The first JSON includes
all 75 problems. The second covers only the selected limits and
controls on two problems.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_report_limits \
    experiments.locality.test_trial_report_recheck experiments.locality.test_trial_report_results
python3 -B -m experiments.locality.trial_report_limits > report-limits.json
python3 -B -m experiments.locality.trial_report_results > repeated-reports.json
```

To collect another recording, use new output paths and the
[pinned worker setup](V15R1.md#reproduce-the-installation-and-schedules).

```sh
python3 -B -m experiments.locality.trial_report_recheck --prepare report-inputs.jsonl.gz
for cpu in 0 2
do
  taskset -c "$cpu" bash experiments/locality/capture_long.sh \
    "$AONOHAKO" "$INSTALL" "$IMAGE" "$cpu" "report-recheck-cpu$cpu" \
    --report-recheck report-inputs.jsonl.gz
done
```
