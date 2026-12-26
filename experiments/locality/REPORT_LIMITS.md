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

## What changes with the direct clients?

Compare the [eight counter fields](trial_counters.py) used to
compute the two clocks. Include nested counters and keep zeros.
Exclude the CPU readings, the estimates themselves, request names
and launch metadata. Compare the full object before displaying a
digest. Keep each client separate. As above, a contradiction at
one deadline forces an error even with arbitrary prices. A single
time per counter vector must also give consistent answers across
deadlines.

### Two reads

The [earlier pair](CLIENT_HISTORY.md#two-reads-followed-by-a-zero-test)
used CPUs 1 and 3. Each arm has 68,988 settled observations.
Both distinguish the two `gcc-split/32768` key layouts that gave
identical worker reports. The dense input measured 8,070,201 ns
and the spread input 17,202,151 ns on all four runs of each client.
They bracket 16 ms in agreement with both native recordings.

On `fractions/clang-divide/1440`, all twelve two-read observations
on `near/ordered`, `near/shuffle` and `wide/ordered` shared one
counter vector. Each predicted 4,511,531 ns. In the first recording
both nearby inputs missed 4 ms and the wide input passed. That
forces at least four wrong observations or one wrong decision
using a single run per input. The saved-register client gave the
same bound. Only the two ordered inputs were constant in that arm.

This was the **only** simultaneous conflict on the original grid
for either direct client. The same minimum applies with one time
across all eight limits. On the 88 selected inputs neither arm
had a conflict with the second recording, or with the 157 input
limits settled across both recordings. The two nearby inputs
changed their native decisions. A zero lower bound only says that
equality of the counters no longer proves an error.

### One fixed client

The [common comparison](ONE_CLIENT.md) uses CPUs 4 and 6. On
the original 75 problems the direct installed library produces
four conflicting groups, forcing 15 wrong observations. It gives
the two 32,768-key inputs the same counters and the same time
of 5,980,897 ns. The experimental client separates them on all
four runs. It estimates 8,064,783 ns for dense and 17,200,678 ns
for spread. These agree with the repeated native decisions at
16 ms.

| Direct client and votes | Observations | Conflicting groups | Minimum errors with one time | First run minimum on CPUs 4 and 6 |
| --- | ---: | ---: | ---: | ---: |
| Installed, original grid | 68,988 | 4 | 15 | 4 and 3 |
| Experimental, original grid | 68,988 | 1 | 4 | 1 and 1 |
| Installed, 88 inputs on repeat | 676 | 4 | 16 | 4 and 4 |
| Experimental, 88 inputs on repeat | 676 | 0 | 0 | 0 and 0 |
| Installed, 88 inputs pooled | 628 | 1 | 4 | 1 and 1 |
| Experimental, 88 inputs pooled | 628 | 0 | 0 | 0 and 0 |

On the original grid the one experimental conflict again involves
the three fraction inputs at 4 ms. The twelve observations agree
on every counter and predict 4,502,439 ns. The repeat no longer
forces any error there. All the minima in the table are unchanged
if the rule can choose a separate answer at every deadline.

### When a longer deadline fails

On the target-ready worker, the 384 inputs yield 4,608 input
limits across both grids. Neither direct client has any conflicts
at the **same** deadline. Even so, in the first recording,
`bestsum/gcc-prefix/1048576/mixed` passed all four held-out votes
at 12 ms and timed out on all four at 16 ms. The two deadlines
were tested in different launches. A single time that passes
12 ms must also pass 16 ms. This forces at least one error per
run for either client, four across the four observations.

The repeat timed out at 12 ms and passed at 16 ms. Both limits
therefore have mixed votes when pooled. There were 4,447 settled
limits in the first recording, 4,430 in the repeat and 4,299
after pooling. The last two sets force zero errors by this test.
The `native_reversals` field lists every settled pass with a
settled timeout at a longer limit on the same input. It is
independent of the predicted times.

## Replay

Run these commands at the repository root. The first two reports
cover the installed worker on the 75 problems and the two selected
problems respectively. The last two repeat the calculation with
the direct counters.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_report_limits \
    experiments.locality.test_trial_report_recheck experiments.locality.test_trial_report_results \
    experiments.locality.test_trial_counter_limits
python3 -B -m experiments.locality.trial_report_limits > report-limits.json
python3 -B -m experiments.locality.trial_report_results > repeated-reports.json
python3 -B -m experiments.locality.trial_counter_limits --tested > two-read-limits.json
python3 -B -m experiments.locality.trial_counter_limits > common-limits.json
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
