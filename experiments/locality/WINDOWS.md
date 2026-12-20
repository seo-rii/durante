# Test submission limits between the original deadlines

## Protocol fixed before the second worker run

A sparse limit grid can miss wrong decisions even on submissions
that passed every test of the grid. [Find gaps](trial_windows.py)
on the same 61 problems, 244 builds and 1,804 worker inputs. For
each build, take the slowest input separately on each of four
installed v15r1 predictions. Keep the original clock and default
settings. Use no per-problem parameters.

* A potential missed timeout needs a limit at or above all four
  predicted peaks and strictly below the minimum of the four later
  native readings on at least one input.
* A potential false timeout needs a limit at or above all later
  native readings for every input and strictly below all four
  predicted peaks.

Use completed native readings at the original largest deadline.
Check strict inequalities in nanoseconds and require a positive
integer limit in milliseconds. Remove deadlines already tested and
exclude any build with a stable error at any original deadline.
Pick the unused millisecond closest to the midpoint of the two
bounds in nanoseconds, breaking ties toward the earlier limit.
[Register the selection](trial_window_replay.py) and the hashes of
every reconstructed native request before collecting new votes.

This selects 110 submissions on 48 problems. The predictions point
to 74 missed timeouts and 36 false timeouts. Test the union of the
selected limits on all four builds of each problem. Include the
original maximum as a control. There are 105 new problem and limit
pairs, 48 controls, 1,408 distinct inputs with a build, and 4,428
distinct requests. The primary endpoint covers the 110 targeted
decisions. Keep the 310 other decisions at the new limits and the
192 controls separate. This deliberately enriched sample cannot
estimate the fraction of errors in ordinary submissions.

## Independent native decisions

Run the [unchanged Aonohako worker](trial_v15r1.py) without the
meter on CPUs 0 and 2. [Reverse the order](long_worker.py) of the
limits and the leading method between CPUs. Keep three runs per
request on each CPU, 26,568 native launches in all. Reserve the
first run on each CPU as a baseline. Four later timeouts on one
input settle the submission as a timeout. Four later passes on
every input settle it as accepted. Report the rest as mixed.
Apply all clocks to the original reports without measuring again
or adjusting costs to the selected deadline.

A predicted error is confirmed only if the new native decision
opposes all four frozen estimates in the registered direction.
An opposite decision refutes the prediction. Mixed native votes
remain in the primary denominator. Check how often results and
CPU times at the repeated controls change.

## Reproduce

Run from the repository root with `PYTHONPATH="$PWD:$PWD/tests"`.
For acquisition use the [worker capture environment](README.md#replaying-the-registered-requests-through-the-worker).
The [request archive](window-requests.json.gz) contains the selected
deadlines and request hashes. Rebuild the executable bodies locally
using the same compilers. The worker checks the original body of
every input, including the output cap and installed client request,
before changing the time limit and removing measurement.

```sh
python3 -B -m experiments.locality.trial_windows > gaps.json
python3 -B -m experiments.locality.trial_window_replay --prepare windows.jsonl.gz
for cpu in 0 2
do
    bash experiments/locality/capture_long.sh "$worker" "$install" "$image" \
        "$cpu" "window-cpu$cpu" --window-limits windows.jsonl.gz
done
```

## Repeating the schedule

We decided to repeat the experiment **after** seeing the first
results. That run confirmed 76 of the 110 suspected errors. The
median ratio of the new to the old native CPU times at the maximum
limit was 1.069. To check how much the result depends on the time
of the run, repeat all 26,568 launches, including refuted cases,
mixed votes, other builds and controls. Use the same request bytes,
server, CPUs, order, limits and original predictions. Leave the
first result intact.

Compare the independent classifications in the two runs. For a
stricter pooled test, exclude the first vote of each CPU in each
run as before. A timeout requires **one and the same input** to
time out eight times. A pass requires every input to pass eight
times. Keep all other submissions as mixed, including any where
different inputs caused the two timeouts and none timed out in
both runs consistently. Use the original denominator of 110 for
the primary comparison. Keep the other 310 and the 192 controls
separate. Repeat the comparison of actual times at the controls.
The two runs share one machine and do not test portability.

## First run

Of 110 submissions with no consistently wrong decision on the old
grid, **76** produced the predicted error at the selected limit.
They span 40 problems. Keep all 110 in the denominator.

| Prediction at selection | Selected | Confirmed | Refuted | Mixed |
| --- | ---: | ---: | ---: | ---: |
| Missed timeout | 74 | 66 | 2 | 6 |
| False timeout | 36 | 10 | 18 | 8 |
| Both | 110 | 76 | 20 | 14 |

At the same limits, 18 of the other 310 submissions had mixed
native outcomes. All four installed predictions matched on 239 and
missed on 53, with 50 missed timeouts and three false ones. Across
the 420 new decisions there were 388 settled cases and **129**
consistent errors. The first native vote on CPU 0 would have made
six errors on this same set. On CPU 2 it would have made three.

All 192 submissions passed the control limit again. For each of
1,408 inputs divide the new mean of four held-out CPU times by its
original mean. The median ratio was 1.069. The 95th percentile of
the larger of the ratio and its reciprocal was 1.559. The extra
time limits reveal genuine disagreements with the new native votes,
but changes in native timing can also shift a boundary.

## Can one conversion fix the errors?

**Even an unrestricted nondecreasing conversion of the installed
estimate must get at least 36 of the original 1,886 settled decisions
wrong on every prediction.** For example, at 64 ms the Rust row
implementation of `bilinear` passed, with a minimum predicted peak
of 45,197,428 ns. The Rust trie for `prefixes` timed out, with a
maximum predicted peak of 23,173,182 ns. A conversion that puts
even one of the trie's predictions over 64 ms must also put all four
of the row implementation's predictions over that limit.

The [calculation](trial_deadline_conflicts.py) gives the best possible
in-sample counts with every reference outcome known in advance.
Each row fits its own conversion to the indicated set. The combined
row uses one conversion for both grids. It uses the first new run,
excludes repeated control limits and keeps the original decisions
at those limits.

| Clock and decisions | Settled | Frozen estimates | Best common multiplier | Best nondecreasing map |
| --- | ---: | ---: | ---: | ---: |
| Installed, original | 1,886 | 57 | 50 | 36 |
| Installed, new limits | 388 | 129 | 35 | 17 |
| Installed, combined | 2,274 | 186 | 89 | 54 |
| Signed loop, combined | 2,274 | 182 | 88 | 50 |
| Installed, three [new problems](CHANGE_PRESSURE.md) | 93 | 7 | 1 | 1 |

For the table, count an error only when all four predictions miss
(`all_wrong`). This favors the estimator. A single correct pass
requires the minimum peak to meet the limit. A single correct
timeout requires the maximum peak to exceed it. For the stricter
`any_wrong` count, use the opposite peak in each case. At equality
a run passes. For the signed loop client on the combined grid the
stricter rule increases the last column to 51.

For a positive multiplier, sweep all exact ratios of limit to
peak. Apply ties together just above the common threshold. For an
arbitrary nondecreasing map, connect a passing decision to a timeout
when its peak is at least as large and its deadline no later.
Every disjoint pair forces one error. A maximum bipartite matching
has the same size as a minimum vertex cover. Removing the cover
leaves a feasible assignment. At any peak take one nanosecond above
the largest timeout limit at or below that peak, or one nanosecond
if there are none. Every remaining pass meets its limit. Taking
the maximum over inputs commutes with this conversion.

These are limits on reusing a final scalar estimate. A different
use of the underlying counters can change the ordering. The counts
give no guarantee for future workloads.

## What repeated

The [second run](trial_window_repeat.py) confirmed 75 of 110 suspected
errors on 42 problems. Under the stricter eight-vote rule, **69 of
110** remain confirmed on 38 problems. These are 63 missed timeouts
and six false timeouts. Fourteen were refuted and 27 have mixed
evidence. The fixed predictions did not change between runs.

| First run ↓ / second run → | Confirmed | Refuted | Mixed |
| --- | ---: | ---: | ---: |
| Confirmed | 69 | 0 | 7 |
| Refuted | 2 | 14 | 4 |
| Mixed | 4 | 4 | 6 |

Two submissions went from a unanimous timeout to a unanimous pass,
`merges/rust-heap` at 21 ms and `sensors/gcc-series` at 13 ms. The
pooled result leaves both undecided. One native run by itself
would hide this change. The table compares submissions. The pooling
rule checks individual inputs directly, so it could also exclude
a pair of timeouts on different inputs.

| Eight-vote test | Matched | Missed timeout | False timeout | Mixed native | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Selected submissions | 14 | 63 | 6 | 27 | 110 |
| Other builds at the new limits | 233 | 40 | 2 | 35 | 310 |
| Repeated controls | 192 | 0 | 0 | 0 | 192 |

At the new limits, installed v15r1 made 111 consistent errors on
358 settled decisions. The original and signed loop direct clients
each made 110. With the [branch correction](CHANGE_PRESSURE.md),
the installed estimate made 110 consistent errors and split on a
further submission. Requiring all four predictions to match still
leaves 111 errors.

Using the pooled outcomes at the new limits, an ideal common
multiplier still misses at least 25 decisions for the installed
clock. A general nondecreasing conversion misses at least 12.

All 1,408 control inputs completed at the maximum limit in each
run. Relative to the original means, the median ratio was 1.083
in the second run and 1.079 for the mean of eight readings.
Comparing the second run directly with the first gave a median
ratio of 1.006, yet 101 inputs differed by more than a factor of
1.30. Controls allow us to compare repeated durations. They cannot
substitute for votes at a shorter deadline.

## Replaying both runs

To collect another round, use the same `windows.jsonl.gz` and the
same options as above, changing only the output directory for each
CPU. Keep those observations separate. The commands below read
the two archived runs. They require no guest execution.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_window_results > first.json
python3 -B -m experiments.locality.trial_deadline_conflicts > bounds.json
python3 -B -m experiments.locality.trial_window_repeat > repeat.json
python3 -B -m experiments.locality.window_view > deadlines.html
```

`first.json` is also the `first` field in `repeat.json`. Compare
`repeat` and `pooled` for the second run and the eight-vote rule.
The pooled first-vote baseline comes from the first run. None of
the first votes enters the reference. The `bounds` field in
`repeat.json` uses the pooled reference on the new limits only.

Open the [Korean viewer](window_view.py) output locally. Select the
first run, second run or pooled result for the new limits. Choose
a clock, filter by problem and decision, inspect the individual
votes or download the current selection as CSV. Where a decision
belongs to a disjoint conflict pair, follow its link to compare
both endpoints. Original grids and the three new problems retain
their own native votes. The viewer reads no network resources.
