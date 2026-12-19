# Integer throughput on longer problems

[Rotation](trial_meter.py) keeps the [Feedback](FEEDBACK.md) register
dependencies and adds a throughput bound for independent scalar
rotates. The [integer controls](INT_UNITS.md) motivated the change.
Every case below used the same untagged library with SHA-256
`00bcf6ba173b33e88eb337ffa677827f9c27e7bfecfbdd7dfae59f33092522fa`, the same v15
[prices](model.json) and the first reading on each core.
No native reference or problem identifier enters the estimate.

## Regression and new cases

The two clients repeated the 39 existing studies with 19,328
instrumented launches. The separate [historical check](CANDIDATES.md)
matched 624/624 unanimous Milan limits on both passes. A further
173/187 inputs were within 30% on both Milan boots.

The next four problems were registered before their measurements.
[Affine updates](AFFINE.md) include long register dependencies.
[Memory and input](ACCESS.md) stress layout, allocation and system calls.
Each of the 72 executable and input combinations received eight direct
CPU measurements and two measurements per meter on each of two
cores. A method is a clear winner if its later median is at least
1.25 times faster on both cores. A time or ratio must fall within
a factor of 1.30 in both directions on each core.

| Direct observations | Clear order | Agreed order | Speed ratio | Time |
| --- | ---: | ---: | ---: | ---: |
| Affine updates | 6/6 | 6/6 | 6/6 | 0/12 |
| Memory and input | 17/21 | 22/27 | 16/30 | 19/60 |

The [buffer](BUFFER_OPS.md) and [page](TOUCHES.md) controls came
later and add 36 cases. Across 2,524 direct cases including the
earlier studies and controls, all four estimates were identical in
1,422 cases. The largest divided by the smallest stayed at or below
1.01 in 2,479.

## Aonohako worker

The worker used identical binaries, input and expected stdout. All
72 cases completed at their largest limit. Compare first readings
with the mean of the two later native readings on each CPU. On
these new programs the first worker reading got all 25 clear orders
right. Rotation got 22. Two reversals involved the Rust frequency
table with 16,777,216 entries. The third involved the GCC one-byte
reader on the 8,192-byte input. Each first worker vote reproduced
58/58 sole winners.
Rotation got 23/58. See [Traffic](TRAFFIC.md) for the follow-up.

Across the full 26 eligible problems, the worker collected 47,808
native votes. We kept all 996 eligible cases at their registered
limits and scored the two grids separately before adding the counts.
The latest short group and the earlier short groups are subsets of
the short total. The four later votes must agree before a decision
enters the last two columns. Counts separated by a slash within a
fraction use the same reference. Paired counts separated by a dot
report the first reading on each CPU.

| Clock | Clear order | Ratio | Time | Decisions out of 7,712 | Sole winners out of 238 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First native | 257/260 | 408/498 | 888/996 | 7,676 · 7,659 | 227 · 221 |
| Direct control | 256/260 | 315/498 | 310/996 | 7,274 · 7,274 | 112 · 112 |
| Rotation | 257/260 | 329/498 | 384/996 | 7,326 · 7,326 | 120 · 120 |

When both reference times were at least a factor of two from a
lower deadline in the same direction, both Rotation predictions
agreed with 4,995/5,024 decisions. In the closest band they agreed
with 275/467. [Duration bands](DURATION.md), [changes of winner](SWITCHES.md)
and [four-way comparisons](FOUR_BUILDS.md) expose different errors.
These experiments are diagnostic. Keep the worker's native verdict.

```sh
python3 -B -m experiments.locality.phase_summary --rotation --brief
python3 -B -m experiments.locality.trial_view --rotation rotation.html
python3 -B -m experiments.locality.trial_switches --rotation
python3 -B -m experiments.locality.trial_ranking --rotation --brief
```
