# A checked read, a register copy and the cost of repetition

[Traversal](trial_meter.py) has SHA-256
`6d4bf517bc8817db9bbf5975c2713c3ec0ce6eb47f507ee58ee0ac0f522a5c51`.
It uses the unchanged [model](model.json) for all programs. This is
a development client. The paired control was built directly from
the v15 source, without the installation note. The [installed
comparison](INSTALLED.md) uses real v15 Aonohako receipts.

## What changed

* A link loaded from a record can feed a loop exit and the following
  iteration's range check. Recording the same transition under two
  different tags erased its history. After a successful check and
  return to the same load, the checked path alone records this hop.
  The same span test applies as for ordinary links.
* In an integer loop a register copy can retain its source's ready
  time. Previously all such credit disappeared at three issue cycles.
  From that point allow one eligible full-width move per whole cycle
  of the throughput bound, including any divider interval. Shorter
  loops retain one opportunity. Copies still consume instruction
  slots and an unrelated move can exhaust the allowance.
* When a carried remainder uses a renamed register, the dependent
  path can cost exactly ten cycles. Keep the 32-visit check at that
  boundary. Tests with 31, 32 and 40 visits caught an early version
  that skipped the check. All results here use the corrected build.

## New programs

Each application has six inputs shared across two methods built with
GCC and Rust. The [two worker batches](TRIAL_LIMITS.md) have eight
deadlines from 16 to 2,048 ms. A clear order requires a speed
difference of at least 1.25× in the same direction in the later native
readings on both CPUs. Ratio and time hits require an error factor of
at most 1.30 on **each** CPU. Deadlines use four agreeing later votes.
The first measurements are the only predictions. Each schedule gave
the same totals below for deadlines and sole winners.

| Worker problem | Clear orders | Speed ratios | Times |
| --- | ---: | ---: | ---: |
| [Minimum spanning tree](JUNCTIONS.md) | 6/6 | 8/12 | 2/24 |
| [Overlapping occurrences](SUBSTRINGS.md) | 6/6 | 10/12 | 0/24 |
| [Subset sums](CHOICES.md) | 8/8 | 8/12 | 2/24 |
| [Matrix products](BILINEAR.md) | 7/7 | 5/12 | 4/24 |

| Batch | Agreements | Missed timeouts | Extra timeouts | Sole winners |
| --- | ---: | ---: | ---: | ---: |
| Searches | 375/381 | 6 | 0 | 6/10 |
| Workloads | 362/375 | 11 | 2 | 10/16 |

The control also got every clear method order right in these batches
and reproduced the same number of sole winners. On the separate
direct launches, Traversal met the same 1.30× absolute bound on
22/48 searches and 15/48 workloads. The direct native readings and
the [worker clock](TRIAL_CLOCK.md) have different process boundaries.

## Two controls

In [Barriers](BARRIERS.md), the largest scattered ring with a guard
took 125 and 131 ms on native CPUs. The first estimate rose from
4.59 ms in the paired control to 90.50 ms. Removing the guard gave
91.86 ms. Both form a long series of dependent reads.

[Columns](COLUMNS.md) isolates a remaining issue with layout.
On the largest unrolled column traversal, changing the row stride by
four bytes more than tripled the native speed on both CPUs. Both
clients predicted a slight slowdown. The [Rust inner product](BILINEAR.md)
and the larger [subset search](CHOICES.md) also lost most of the
response to an input change. These cases are useful development
evidence for later clients.

## Historical checks

On the same [480 cases](CANDIDATES.md) the client recovered 221/234
stable algorithm orders, 65/65 twofold slowdowns and 17/24 fourfold
slowdowns. It reproduced 125/151 sole winners on either schedule
versus 99 and 98 for its control. Metered CPU time increased 8.90%
on these cases and 5.73% on the [654 earlier cases](PEERS.md).

## Cumulative results

The [summary](phase_summary.py) with `--traversal` covers 71 studies
and 3,124 executable and input combinations. Across four fresh
executions each, 1,832 estimates were identical and 3,048 varied
by at most 1%. Metered CPU time was 1,261.91 seconds compared
with 1,182.45 for the paired control (+6.72%). The ratio to the
sum of corresponding native medians was 4.83.

The worker comparison covers 1,372 cases, 65,856 native launches
and 5,488 separate installed measurements. At a 25% margin on
both CPUs Traversal got 376/376 algorithm orders right. At a 10%
margin it got 465/482. With no minimum margin the score was 553/618.
Of 686 speed ratios, 431 were within a factor of 1.30 on both CPUs.
For individual times the corresponding score was 495/1,372.

The two schedules matched 10,190 and 10,191 of 10,623 unanimous
worker decisions. At the 345 limits where exactly one method passed
they both recovered the correct winner 234 times. Installed v15
matched 9,998 decisions and 151 winners. On all eligible inputs of
a problem at once, 35/60 [split sets](SUBMISSIONS.md) matched.
The first estimates on both CPUs reproduced all 33 clear [changes of winner](SWITCHES.md).
Across the 343 [four-build comparisons](FOUR_BUILDS.md) there
were 73 clear winners and Traversal recovered 65.
