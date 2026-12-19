# Would repeating a run change the winner?

For each eligible executable and input at the longest worker deadline,
use **four** times per clock. On each of the two CPUs take native votes
two and three and both estimates from that CPU's instrumented runs.
This excludes the first native vote, which remains a separate prediction
in the [one-shot comparison](TRIAL_LIMITS.md). Each time must be a
complete reading. A censored method also excludes its pair.

Compare the largest reading with the smallest. At 1%, the upper
endpoint may equal 1.01 times the lower endpoint. For a pair of
algorithms, compare the slowest run of one with the fastest of the
other. Only strictly disjoint ranges yield an order. A single touch
makes the pair unresolved. A clear pair needs a gap of at least
1.25× between the nearest endpoints of the native ranges.

[The check](trial_stability.py) counts a match only if **every** choice
of one device reading per method gives the same strict order as every
choice of one worker reading per method. Opposite disjoint ranges are
reversals. Overlapping device ranges are neither matches nor reversals.
A clear match only requires the correct order on the device.
The two methods share a compiler and input. Each method uses
one fixed executable throughout.

Repetition evaluates precision and order. The [accuracy of the time
scale](RATE.md) and [actual deadline decisions](INSTALLED.md) require
separate checks. Only the first observation supplies an estimate in
those tests. A consistently wrong answer can be very repeatable.

## Deadlines in whole milliseconds

Run `python3 -B -m experiments.locality.trial_installed --all` and
inspect `repeat_limits` in each batch. For four times ranging from
`low` through `high` nanoseconds, a positive limit `m` in milliseconds
can give different verdicts exactly when
`low <= m * 1_000_000 < high`. Equality passes. Integer division gives
the first and last such limits even when a time exceeds 2⁵³ ns.

* `affected` counts each case once if any limit splits its readings.
  `case_limits` counts each distinct case and limit together.
* `either_1pct` requires at least one split with a reading at least 1%
  below or above that deadline. `both_1pct` requires both margins at
  the same deadline. The 5% columns apply the same inclusive rule.
  All four fields count cases.

The estimates for the installed worker come from its own four reports.
The control and the [Writeback diagnostic](WRITEBACK.md) use their own
four measurements. The native worker times are the four later votes at
the longest deadline. This projects verdict differences from complete
readings. Actual decisions at the eight scheduled limits are evaluated
separately.

### Results across 1,660 worker cases

| Clock | Cases with a split | Case and limit combinations | Either side ≥1% | Both sides ≥1% | Both sides ≥5% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native worker | 1,347 | 6,706 | 1,344 | 1,238 | 796 |
| Installed v15 | 15 | 15 | 1 | 0 | 0 |
| Direct control | 16 | 16 | 4 | 0 | 0 |
| Writeback | 17 | 17 | 5 | 0 | 0 |

Writeback gave identical readings on 965 cases and stayed within
1% on 1,573. The native ranges were disjoint for 527 of 830 pairs.
Of the 334 pairs with at least a 1.25× gap between the closest native
endpoints, 331 retained the same order across all four estimates per
method. The [single-reading check](WRITEBACK.md#all-55-worker-problems)
uses the mean of two later native times on each CPU and therefore
qualifies more pairs.

## Earlier check

On [Traversal](TRAVERSAL.md) the four native observations stayed within
1% for 3/1,372 cases. The paired control did so for 1,318 and Traversal
for 1,309. Native ranges separated 453 of 686 algorithm pairs. Traversal
matched 433 and reversed 20, including zero reversals on the 289 clear
pairs. The control matched 421, including 273 of the clear pairs.
