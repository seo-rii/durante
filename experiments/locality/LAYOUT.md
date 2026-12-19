# One device across different memory layouts

Use the [local command](TRIAL_RUN.md) to run any trusted program with
known output. The [Layout client](trial_meter.py) has SHA-256
`02f27a49b56eec4891e30243764403487eb99018ba05b0d4b6f1088d19bec46c`.
For a given execution, all estimates come from one report and the same
[prices](model.json). No measurement on a reference CPU is required.
The paired control in these tests is a build of the v15 source. The
[installed comparison](INSTALLED.md) uses separate Aonohako receipts.

## Changes since [Traversal](TRAVERSAL.md)

* A fixed read stride of at least 512 bytes that changes the offset
  within a 64-byte line gets half the sparse access cost, subject
  to the existing cold-page and distance tests. Two samples can share
  that allowance when their steps match. Variable steps and store
  streams keep their prior cost.
* Two sampled address expressions can stand for a group of two,
  four or eight reads each. When the group advances a multiple of
  1,024 bytes per read, count pressure from the individual steps up
  to the existing block limit. This approximates conflicts in
  unrolled loops. Two locations cannot recover every displacement
  or determine actual cache set occupancy.
* A load feeding a conditional move can cross a long distance on
  successive iterations. Apply the existing comparison latency
  bands at 512 KiB, 1 MiB and 4 MiB only on a new page in the recent
  history. Subtract pressure already charged to the dependency.
  Alternating between two hot pages does not keep paying this cost.

## Evidence

[Columns](COLUMNS.md), [matrix products](BILINEAR.md) and
[subset sums](CHOICES.md) informed these changes. Use them to
check the mechanism. We fixed the client before measuring two new
programs, a [vertical box filter](SCREENS.md) and a
[ticket lookup](TICKETS.md). Each has two algorithms in C++ and
Rust and six inputs, for 48 new executable and input combinations.
Both problems hold the requested result or the multiset of queries
fixed across a change of layout or order.

### First use on two programs

Layout picked the faster algorithm on both CPUs in 17/21 worker
comparisons at a 1.25× margin. The paired control got 18/21 right.
Of 24 worker speed ratios, 4 were within a factor of 1.30 of both
CPUs. Of 48 absolute times, 18 met that bound. On the separate C
timer reference the two corresponding counts were 5 and 20.

Across 2,304 actual worker launches at eight limits, four later
votes agreed on 371 of 384 decisions. The first native votes
matched 370 and 371. Layout matched 359 in both schedules, missing
11 timeouts and adding one. The paired control matched 358.
When just one method passed, both clients identified that method
and rejected the other in 7/12 cases.

In the [filter](SCREENS.md) the estimate missed most of the padding
effect. In the [ticket search](TICKETS.md) it lost the movement of
a Rust comparison index. Both findings informed [Address](ADDRESS.md).

### Historical programs

On the [480 cases](CANDIDATES.md), Layout got 221/234 stable orders,
65/65 twofold and 17/24 fourfold slowdowns. Each schedule matched
125/151 sole winners. Total CPU for instrumentation rose by 7.20%
on those cases and 5.94% on [654 previous cases](PEERS.md).

### Cumulative results

The [summary](phase_summary.py) with `--layout` includes 73 studies.
Of 3,172 combinations of executable and input, 1,844 gave exactly
the same estimate on all four launches and 3,103 stayed within
1%. Total host CPU time was 1,200.79 seconds for Layout and
1,125.18 for the control (+6.72%). The sum of the native medians,
weighted by the number of instrumented launches, was 264.59 seconds.

In 1,420 worker cases on 45 problems there were 68,160 native
launches and 5,680 installed v15 measurements. The first Layout
reading got 392 of 397 clear method orders right on both CPUs.
It missed four [ticket searches](TICKETS.md) and one shuffled
[Rust predecessor query](NEIGHBORS.md). At a 1.10× native gap the
score was 482/504, at any agreed gap 573/641. With a 1.30× error
bound on both CPUs, 439 of 710 ratios and 518 individual times
qualified. Installed v15 got 380 of the clear orders right and
met those bounds on 406 ratios and 413 times.

Of 10,994 unanimous decisions both schedules reproduced 10,552.
There were 416 missed and 26 extra timeouts. At limits where
only one method passed, Layout recovered 244/357 winners versus
158 for the installed client. At the [whole test set](SUBMISSIONS.md)
level the counts were 38/61 and 17/61. Layout recovered 33 of 37
clear [switches](SWITCHES.md) and 65 of 79 clear [winners among
four builds](FOUR_BUILDS.md). See [the two historical misses](CANDIDATES.md)
when comparing the same estimates with Milan.
