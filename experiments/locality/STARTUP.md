# Estimating the Aonohako worker clock

The [local command](TRIAL_RUN.md) now uses the
[counter-based worker projection](PROJECTION.md). This page records
the earlier affine baseline, reproduced by [trial_startup.py](trial_startup.py).
It scales a single [Writeback](WRITEBACK.md) estimate by 1.154404 and adds
about 0.668 ms. On two new problems it reduced deadline errors from 31
to 16. It still missed 15 timeouts, and it wrongly timed out one passing
case. Native worker CPU time remains the basis for judging.

## How the clock is fixed

The [replay](trial_startup.py) uses 1,660 completed combinations of
executable and input across 55 worker problems in 24 batches. For each
combination, X is the mean of the two first Writeback estimates, one
per CPU. Y is the mean of the four later native worker times at the
batch's longest deadline. The first native run stays available for
comparison. A timeout in any of the six runs excludes that duration
from calibration and timing comparisons. Its deadline votes still count.

We compare three ways to convert the first estimate on **one** CPU.

* **Rate** uses the [median paired ratio](trial_rate.py) on the same
  training cases as the other conversions.
* **Startup** adds the median of Y − X, with a minimum of zero.
* **Joint** splits the cases at the median of X, putting ties in the
  lower group. A line through the two groups' coordinate-wise medians
  gives the slope. The median residual at that slope gives the offset.
  An empty upper group, nonpositive slope or negative offset selects
  the rate alone. The offset measures a common discrepancy and cannot
  identify how much time process launch takes.

After fitting the joint conversion on the historical data, we fixed
the following formula for the two new problems and the original local command.
Here `ns` is the original Writeback estimate in nanoseconds.

```text
projected_ns = ceil((16,689,000 × ns + 9,660,004,738,375) / 14,456,807)
```

No input name, program identifier, language, limit or measured host
duration enters this calculation. Integer deadlines include equality.
Timing error and method ratios use exact fractions before rounding.

## Historical cross-validation

Each round removes a whole batch, fits on the other 23 and scores
only the omitted batch. The replay rejects repeated problems and
executable hashes between batches. The rows below pool those 24
rounds. They measure how the fitting rule generalizes across these
programs. The underlying Writeback implementation had already seen
most of them during development.

At each deadline, the two later votes on each CPU must all agree.
That leaves 12,894 of 13,280 decisions. A sole finisher requires
agreement on both methods with exactly one accepted. For a timing
or ratio hit, both CPU estimates must be within a factor of 1.30 of
their respective references. Paired results show CPU 0 / CPU 2.

| Clock | Times / 1,660 | Method ratios / 830 | Matching decisions / 12,894 | Missed timeouts | False timeouts | Sole finisher / 385 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First native | 1,434 | 641 | 12,837 / 12,826 | 23 / 35 | 34 / 33 | 367 / 360 |
| Writeback | 558 | 515 | 12,435 / 12,435 | 433 / 433 | 26 / 26 | 260 / 260 |
| Rate | 941 | 515 | 12,627 / 12,627 | 107 / 107 | 160 / 160 | 323 / 323 |
| Startup | 952 | 533 | 12,617 / 12,617 | 174 / 174 | 103 / 103 | 273 / 272 |
| Joint | 1,021 | 518 | 12,643 / 12,644 | 122 / 121 | 129 / 129 | 296 / 297 |

At 2, 4 and 8 ms, the joint conversion reduced errors from 282 to
97 / 96 across 2,695 decisions. Across all deadlines it added 103
false timeouts per CPU compared with Writeback. Rate recovered more
sole finishers. A common positive slope and offset preserve the order
of the unrounded estimates, while an offset can shrink their ratios.

## Two new problems

[Matching colors](COLORS.md) and [interval coverage](SPANS.md) each
have two methods, two compilers and six inputs. The original worker
votes ran on kernel `6.1.0-58-cloud-amd64`. These 48 new cases used
`6.1.0-59-cloud-amd64` with the same worker executable, runtime image
and CPU model. The [request manifest](density-requests.json.gz) pins
the expected kernel independently of the receipts. These cases stay
outside the earlier campaign totals.

The worker produced 2,304 votes at 2, 4, 8, 16, 32, 64, 128 and
256 ms. All cases completed at 256 ms. Four later votes agreed on
372 of 384 decisions. The two prediction schedules gave identical
counts for every conversion on this set.

| Clock | Times / 48 | Method ratios / 24 | Matching decisions / 372 | Missed timeouts | False timeouts | Sole finisher / 21 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First native | 48 | 24 | 370 / 371 | 1 / 1 | 1 / 0 | 21 / 20 |
| Writeback | 4 | 11 | 341 | 31 | 0 | 9 |
| Rate | 33 | 11 | 351 | 21 | 0 | 10 |
| Startup | 28 | 11 | 355 | 15 | 2 | 10 |
| Joint | 32 | 12 | 356 | 15 | 1 | 10 |

The joint conversion reduced the median error factor from 1.646 to
1.127, but the 95th percentile still reached 3.404. Writeback picked
the faster method in 16 of 19 comparisons with at least a 1.25× gap
on both CPUs. All three reversals occurred with the Rust histogram
at 4,096-byte spacing. At 32,768 cards per team the histogram took
13.77 / 12.79 ms against 3.62 / 4.01 ms for sorting and merging.
The projection gave 2.79 / 2.81 ms for the histogram and
3.92 / 3.91 ms for the merge. Changing a common clock cannot repair
that reversal. The [first-write controls](TOUCHES.md) offer a way
to test the cost of dispersed updates independently.

The [Indexed follow-up](INDEXED.md) kept this conversion fixed and
recognized memory arithmetic in one instruction. It corrected the
two larger Rust comparisons. The 4,096-card input still reverses.

Direct acquisition took 1,152 launches. Both Writeback passes used
16.49 CPU seconds against 15.48 for the paired control (+6.52%).
The first Writeback pass cost 9.39 times the summed native medians.
The projection adds arithmetic after measurement and launches no
additional guest. The Aonohako Go test matched all 33,048 original
model estimates, including 384 new counter vectors.

## Offline reproduction

From the Durante root, the first command produces the cross-validation
and independent results. The viewer displays the original measurements
and native votes, including the two new problems.

```sh
python3 -B -m experiments.locality.trial_startup
python3 -B -m experiments.locality.trial_worker --density
python3 -B -m experiments.locality.trial_limits --density
python3 -B -m experiments.locality.trial_replay --density
python3 -B -m experiments.locality.trial_view --writeback writeback.html
python3 -B -m unittest experiments.locality.test_trial_startup experiments.locality.test_trial_run
```
