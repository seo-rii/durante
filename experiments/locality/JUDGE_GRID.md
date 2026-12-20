# Can a single installed report replace the native worker?

## All 75 problems

**Keep native judging enabled.** The extended replay adds ballots,
rectangle sums, return intervals and subset sums to the original
71 problems. It uses the same installed client, clock, eight limits
per problem and voting rule throughout. Only the original recordings
count here. The [repeated grids](SAVED_UPDATES.md) have their own
denominators.

| Problems | Inputs with a build | Settled submissions | Mixed | Missed timeouts | False timeouts | First native errors on CPUs 0 and 2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 55 used to fit the worker clock | 1,660 | 1,698 | 62 | 38 | 7 | 9 and 16 |
| 20 added later | 560 | 614 | 26 | 58 | 3 | 9 and 8 |
| All 75 | 2,220 | 2,312 | 88 | 96 | 10 | 18 and 24 |

The four estimates agreed on every submission decision. Errors
affected 46 problems. At the input level the first estimates on
the two CPUs missed 388 and 387 of 17,247 settled decisions. The
first native runs missed 86 and 103. Another 513 input limits
had mixed votes.

| Problems | Within 1.30× | Median factor | 95th percentile | Correct method orders | Measurement cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original 55 | 1,244 / 1,660 | 1.153 | 1.697 | 441 / 446 | 5.77× |
| Later 20 | 373 / 560 | 1.155 | 3.061 | 106 / 113 | 8.25× |
| All 75 | 1,617 / 2,220 | 1.154 | 1.921 | 547 / 559 | 6.15× |

The 8,880 installed reports used 940.782 CPU seconds. The same
number of completed native controls used 153.095. The original
deadline grids contain 106,560 native launches including controls.

The raw estimate made 174 submission errors. Even after seeing
every settled decision, the best common multiplier of the worker
estimate leaves at least 84 errors. A nondecreasing conversion
leaves at least 66. Both CPUs still missed 14 timeouts in the
1,812 settled submissions outside a factor of two. These numbers
describe this suite on a shared machine.

A [separate check](REPORT_LIMITS.md#which-disagreements-repeated)
found two inputs with identical complete work measurements and
opposite verdicts in both native recordings. A new conversion
alone cannot distinguish those inputs.

## Original 71 problems

The installed v15r1 client and the
public worker clock missed 85 timeouts and predicted nine extra
ones across 2,186 settled submission limits. All four predictions
made the same mistakes. They affected 43 of 71 problems. The first
native run on each CPU made 18 and 21 errors respectively.

The [replay](trial_judge_grid.py) uses 8,368 installed reports and
100,416 native launches. Each problem has four builds and its original
eight deadlines. The [selected limits](WINDOWS.md) stay out of these
totals. All estimates come from ordinary installed runs. Each report
gets the same price table and worker conversion. Neither uses the
problem, build, input size or deadline to choose a price.

## Original limits

Vote on each input using the last two of three runs on CPU 0 and
the last two on CPU 2. An input with four timeouts decides the
submission. Acceptance requires all four votes to pass on every
eligible input. Exclude the other submissions as mixed. Preserve the
first run on each CPU as a native baseline. For each measurement
pass use the largest prediction across the build's inputs. A value
equal to the deadline passes.

| Problems | Inputs with a build | Settled submissions | Mixed | Missed timeouts | False timeouts | First native errors on CPUs 0 and 2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 55 used to fit the worker clock | 1,660 | 1,698 | 62 | 38 | 7 | 9 and 16 |
| 16 added later | 432 | 488 | 24 | 47 | 2 | 9 and 5 |
| All 71 | 2,092 | 2,186 | 86 | 85 | 9 | 18 and 21 |

The two CPUs' first estimates agreed on every submission.
At individual input limits they made 344 and 343 errors out of
16,247 settled cases. Another 489 had mixed votes. The first native
runs made 84 and 97 errors. The raw time before worker conversion
missed 152 settled submission decisions. In this comparison the
worker conversion reduced that count to 94.

For each input compare each CPU's first estimate to the mean of the
four later native times at the largest deadline. Use the larger
factor, counting underestimates and overestimates symmetrically.
The cost column divides total metered CPU time by total native CPU
time for the same number of completed runs.

| Problems | Within 1.30× | Median factor | 95th percentile | Correct method orders | Measurement cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original 55 | 1,244 / 1,660 | 1.153 | 1.697 | 441 / 446 | 5.77× |
| Later 16 | 293 / 432 | 1.152 | 3.220 | 77 / 80 | 7.89× |
| All 71 | 1,537 / 2,092 | 1.153 | 1.888 | 518 / 526 | 6.04× |

A method order requires a native gap of at least 1.25× in the same
direction on both CPUs for the same compiler and input. The first
estimates must rank both methods correctly on both CPUs. The worst
time error was 7.735× on the largest random GCC Cartesian drift case.

These are tests of specific programs on a shared host. They include
development inputs and later problems designed to exercise known
weaknesses. The rates describe this suite. They cannot estimate a
production failure rate. Historical batches use the native server
on which their deadlines were recorded. Every installed estimate
uses the same v15r1 client. Across the full set, metered runs used
897.735 CPU seconds and native runs used 148.705.

## Limits of changing the time conversion

The [conflict check](WINDOWS.md#can-one-conversion-fix-the-errors)
can choose a common conversion after seeing every native answer.
Give the conversion credit if even one of the four measurements
lands on the right side of a deadline. A single multiplier still
leaves at least 74 errors. Any nondecreasing conversion of the
worker estimate leaves at least 59. The corresponding lower bounds
for the raw estimate are 86 and 60. These bounds apply to a single
scalar. New observations can change the ordering.

Even with a factor of two around each first worker estimate, 11 of
1,718 settled submissions outside that interval still timed out when
the prediction said they would pass. Both CPUs had these errors.

## Plan for the repeated run

Freeze [the selection](trial_grid_recheck.py) before launching a
second worker run. Take every settled timeout where twice the largest
of four predicted peaks is at most the limit. Also take every settled
pass where the smallest prediction exceeds twice the limit. This
selects 11 missed timeouts on six problems. Keep the original
prediction and repeat the native measurement. Include **all four
builds** at each chosen limit and the original maximum as a control.

| Problem | Selected ms | Control ms |
| --- | ---: | ---: |
| Branch layout | 32 | 256 |
| Credits | 32 | 256 |
| Drift | 16, 32 | 256 |
| Keyslots | 16 | 256 |
| Prefixes | 64 | 2,048 |
| Rainfall | 16, 32 | 256 |

Use the original request digests for all 184 inputs with a build.
The plan requires 2,592 fresh native launches. Report 11 selected
decisions, 21 others and 24 controls separately. Count a repeat
as a confirmed error if its held-out verdict agrees with the original
one. Count a settled reversal and a mixed vote separately. Also
require the same input to decide a timeout in both runs for the
stricter eight-vote comparison. Retain all control outcomes. This
selection tests reproducibility of known errors.

## Did the errors recur?

**Nine of the eleven original misses recurred.** Two became mixed
and none became a settled pass. Each confirmed timeout had at
least one individual input that timed out in all eight later votes.
The [registered selection](https://github.com/seo-rii/durante/commit/4ffac1d287015dee4c06d5beec72c01f03d944e3)
preceded all 2,592 additional runs. The [comparison](trial_grid_results.py)
kept the same four estimates throughout.

| Group | Original correct / wrong / mixed | Repeat correct / wrong / mixed | Eight votes correct / wrong / mixed |
| --- | ---: | ---: | ---: |
| Selected | 0 / 11 / 0 | 0 / 9 / 2 | 0 / 9 / 2 |
| Other builds and limits | 4 / 7 / 10 | 3 / 11 / 7 | 2 / 7 / 12 |
| Maximum limit controls | 24 / 0 / 0 | 24 / 0 / 0 | 24 / 0 / 0 |

The two mixed targets were the Rust diagonal build on drift and the
Rust split build on rainfall, both at 32 ms. The largest deadline
allowed all 184 inputs to finish on both CPUs. Reclassifying those
completion times at 32 ms gave a unanimous timeout on the drift
case but mixed evidence on the Rust weighted credits build. At the
actual 32 ms deadline the latter timed out on all eight held-out
votes for one input. This is why the deadline comparison uses
native verdicts collected at the tested limit.

The median ratio of new to original mean completion times was
0.987. Across the 184 cases, 137 means agreed within 1.30× in
either direction. The largest factor was 1.779.

## Replay

From the repository root the following commands only read archives.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_judge_grid experiments.locality.test_trial_grid_recheck
python3 -B -m experiments.locality.trial_judge_grid > judge-grid.json
python3 -B -m experiments.locality.trial_judge_grid --extended > judge-grid-75.json
python3 -B -m unittest experiments.locality.test_trial_grid_results
python3 -B -m experiments.locality.trial_grid_results > grid-results.json
```

To collect an independent recording, use the
[worker setup](V15R1.md#reproduce-the-installation-and-schedules)
and fresh output paths. The request builder checks the original
executable, streams and every selected deadline.

```sh
python3 -B -m experiments.locality.trial_grid_recheck --prepare recheck.jsonl.gz
for cpu in 0 2
do
  bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$cpu" \
    "recheck-cpu$cpu" --grid-recheck recheck.jsonl.gz
done
```
