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
