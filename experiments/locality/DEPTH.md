# Serial and parallel pointer walks

A chain of eight dependent reads can occupy a single loop body.
Splitting the work among independent address registers lets several
reads proceed at once. Depth measures both the number of distinct
chains and how many dependencies each contains.

## Fixed rule

The bare client digest is
`d79ab26aa099f8b5d3f6354bc42c1cea1d56076a244ec2e944f20f0f378f3d79`. The
[instruction clock](trial_meter.py), REP accounting, sampling schedule
and [v15 prices](model.json) stay fixed. Every executable uses the
same observation. No input name or native time is available to it.

For a serial chain the ordinary sampler rotates the observed link
among identical reads. For parallel walks it requires the same
number of self-fed loads per lane, fixed bases and no unrelated
memory operation. It observes the first lane. A warm history needs
at least two jumps of 1 MiB or more in eight observations, including
one of at least 8 MiB, to qualify for the wide delay. A fresh wide
step costs 256 modeled cycles on one critical path. Two lanes can
also expose half of a middle-tier wait. A repeated source can be
cheap even when a jump crosses a large distance.

In the [offset ring](CHASES.md) that motivated the change, the
estimate for 786,432 serial loads rose from 15.48 ms at 2 MiB to
47.93 ms at 16 MiB. [Overlap](OVERLAP.md) had predicted a drop
to 10.81 ms. At 2 MiB the estimate for two lanes moved from 5.37 ms
to 8.22 ms. The eight native readings on each CPU stayed fixed.

## First measurements

The independent [full-pointer control](SPOKES.md) has 24 inputs.
Depth picked the faster lane count in 12 of 12 comparisons. Changing
only the unroll still made the largest serial walk look 1.55 times
faster. The separate [Cursors study](CURSORS.md) checks this limit.

The [circular courses](PURSUIT.md) and [departure queries](NEIGHBORS.md)
add 48 executable and input pairs. All programs ran at the same
eight limits from 16 to 2,048 ms. At 19 method comparisons with a
25% lead on both CPUs, Depth ranked 13 correctly. The six reversals
occurred on shuffled courses where both builds read an index and
a payload together. It matched 338 of 368 agreed limit decisions
and only two of the 15 sole winners. These measurements became
development evidence for Cursors.

## Cumulative check

Three votes per CPU at each of eight deadlines yielded 55,488
[worker decisions](TRIAL_LIMITS.md) across 34 problems. Compare a
single reading on each CPU to its two later readings. The table
uses the first reading on both CPUs for times, ratios and order.
At deadlines the four later votes must agree. The two decision
columns keep the first readings on CPUs 0 and 2 separate.

| First observation | Clear orders / 308 | Ratios within 1.30× / 578 | Times within 1.30× / 1,156 | Decisions / 8,936 | Sole winners / 294 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Worker CPU | 305 | 471 | 1,030 | 8,897 · 8,880 | 281 · 276 |
| Installed v15 | 295 | 347 | 350 | 8,364 · 8,364 | 118 · 118 |
| Direct control | 294 | 349 | 340 | 8,361 · 8,362 | 118 · 118 |
| Depth | 302 | 375 | 442 | 8,516 · 8,517 | 186 · 186 |

At a twofold margin or more, 5,827 of 5,848 decisions matched.
[Whole submissions](SUBMISSIONS.md) require all the inputs of the
same executable to meet a common deadline. The exact passing set
matched on 26 of 49 grids where the four builds split. The slowest
passing build had a lower estimated peak than every failing build
on 46 of those grids. A single multiplier chosen with hindsight
could recover at most 40. No adjustment enters the measured results.

Across all 2,788 direct cases, 1,607 estimates repeated exactly
and 2,733 agreed within 1%. The paired control and Depth used
892.42 and 944.86 host CPU seconds (+5.88%). The latter is 4.43×
the native CPU cost at equal launch counts. These are local
diagnostics. The [installed worker](INSTALLED.md) used its own
separate set of 4,624 observations.

## Reproduce offline

```sh
python3 -B -m experiments.locality.phase_summary --depth --brief
python3 -B -m experiments.locality.trial_view --depth depth.html
python3 -B -m experiments.locality.trial_limits --routes
python3 -B -m experiments.locality.spokes
```
