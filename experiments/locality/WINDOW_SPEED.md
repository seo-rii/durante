# Did skipping divisions make ordinary measurement faster?

**Keep the existing client.** Across 48 problems, the candidate
used 665.801 child CPU seconds and the control used 661.412.
The candidate was faster on 647 of 1,408 cases and 18 of 48 problems.
These measurements do not support changing the default path.

## What changed

The [experimental patch](probe/branch-window.patch) uses the full
remaining allowance for a cold stream when the result of the division
would be discarded. For a short branch with block length n from 1
through 11, precompute the rounded value of 512 × 12 / n. Subtracting
512 then gives the original rounded value of 512 × (12 − n) / n.
Keep the separate parity case and the same caps.

In an exploratory comparison on the three [new problems](CHANGE_PRESSURE.md)
we interleaved four implementations, rotating the order four times
on each of two CPUs. This patch used 0.67% less CPU than the signed
loop client. A shorter dividend saved 0.23% and a reciprocal table
cost 0.36% more. Only the first patch continued to the larger test.
We excluded all three problems from that comparison.

## Matched comparison

Use the 1,408 cases enrolled in the [limit study](WINDOWS.md).
The selection used timing errors of installed v15r1 on the original
deadline grid. No native outcome at the new limits entered this
comparison. Each case uses the original executable, input and output
digests. Verify the installed v15r1 runtime, both diagnostic libraries
and the [ordinary live counter protocol](trial_entry.py).

Sort the case names by SHA-256. Alternate ABBA and BAAB with A as
the control on CPU 1. Reverse both the sequence of cases and the
starting client for each case on CPU 3. The 11,264 child launches
include startup and reporting. Candidate selection, compilation and
replay analysis run outside the child CPU timer. The host was shared
and ASLR was enabled.

| CPU | Control s | Candidate s | Change | Cases faster | Median ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 332.980 | 337.674 | +1.41% | 649 | 1.0027 |
| 3 | 328.431 | 328.126 | −0.09% | 701 | 1.0002 |
| Both | 661.412 | 665.801 | +0.66% | 647 | 1.0023 |

Sum the two repetitions per client before comparing each case.
The combined row sums both CPUs before dividing. Removing any
one problem still left the total change positive, between +0.33%
and +0.94%. The direction differed between CPUs. Generated code
layout and host conditions can also change the cost.

Apply the same public worker projection to both clients. For every
input, compare the two adjacent pairs of different clients and the
two pairs of repetitions of the same client. Test the union of old
and new deadlines, including the repeated maximum just once.
Each comparison has 28,568 decisions per CPU. The number of
disagreements between clients was three on CPU 1 and six on CPU 3.
Repeats within a client gave three and six too. Equal totals do
not imply that the same reports or decisions changed.

## Reproduce

From the Durante experiments checkout, run

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_window_speed
python3 -B -m experiments.locality.trial_window_speed > window-speed.json
```

The [replay](trial_window_speed.py) checks both archived schedules
and gives the CPU costs by problem. To measure again, start from
the [signed loop source](https://github.com/seo-rii/durante/commit/6cd66e3db40e138cd0a357b44b2f8e7b18874668)
in a separate checkout. Use the [release build](ROWS.md#fresh-capture)
before and after applying the experimental patch with `git apply`.
Point `CLIENTS` at those two libraries, `DRRUN` at the v15r1 launcher
and `OUT` at an existing output directory. Use equal-length library
paths and new output names. The capture command rebuilds the
original inputs and selects the registered subset.

```sh
for cpu in 1 3
do
    taskset -c "$cpu" python3 -B -m experiments.locality.trial_window_speed \
        --cpu "$cpu" --drrun "$DRRUN" --base "$CLIENTS/base.so" --plus "$CLIENTS/plus.so" \
        --capture "$OUT/window-speed-cpu$cpu.json.gz"
done
```
