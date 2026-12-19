# Reuse over time and conditional updates

The [Resident](RESIDENT.md) sampler put a 16,384-node subset close to
the cost of a full 262,144-node ring despite a large difference on
both native CPUs. A second gap in [rolling rows](COMMON.md) reversed
the order of two compilers. An input with frequent mismatches can
leave a comparison result live for a long sequence of cells.

## A shared rule

Recurrence has SHA-256
`5d9efd3fa22d0353ee73f3de295788193ac62760c01a295e2b26a091c491a912`.
The sampler estimates how many recent loads at a site revisit a
source, giving older observations progressively less weight.
At each probe the estimate loses 1/512 of its value and gains one
for a hit. At 256 consecutive misses it clears. Upper bounds on
uncovered load latency fall as the hit count rises. A missing hit
can still be due to a collision in the small history.

A separate test checks whether a conditional move selects between
a loaded scalar and the previous result. If the following block
stores that register to the same cell and returns to the comparison
at the next index, account for a carried load. The charge covers at
most four cycles after existing allowances. Skipped columns, a reset
or unrelated store all break this evidence. No problem or compiler
identifier enters the client or [price list](model.json).

## Unseen cases

[Edit distance](EDITS.md) and [increasing subsequences](TAILS.md)
gave 48 new build/input cases and 2,304 worker launches. The
candidate got 18/18 clear method orders, reproduced all seven sole
winners and matched 371/375 stable decisions with two missed and two
extra timeouts. The control achieved the same decision counts.
Only 9/24 method ratios and 16/48 durations were within 1.30× on
both workers. In particular, GCC's Fenwick loop reverses one result
at a smaller gap. See the [gap analysis](GAPS.md).

[Working set transitions](SEASONS.md) add 24 direct controls. All
four readings put a walk confined to the smallest subset ahead of
either mixed walk, followed by the full walk. Intermediate sizes
are less reliable. Changing the order of the same two phases can
change both the native and simulated durations.

## Existing references

The [historical replays](CANDIDATES.md) give 221/234 orders for
algorithms, 65/65 detections at 2× and 125/151 exact sole winners.
The [two older CPU types](SAPPHIRE_PAIR.md) separate 100 input pairs
on the same executables. Recurrence got every such order. Close and
disputed pairs are still excluded. All prior observations used for
development remain regression evidence.

## A single clock with the same input order

Use `--recurrence` with [phase_summary](phase_summary.py) to include
the first runs of [edit distance](EDITS.md), [increasing subsequences](TAILS.md)
and the [phase transitions](SEASONS.md). Of 2,980 direct cases, 1,734
gave equal first estimates on the two CPUs and 2,915 were within 1%.
The [worker](TRIAL_LIMITS.md) supplied 61,248 native launches on
1,276 cases. Of the 9,867 case and deadline combinations with four
agreeing later votes, Recurrence matched 9,456, missed 386 timeouts
and added 25 on each first schedule. The [installed worker](INSTALLED.md)
matched 9,262. Where exactly one method passed, Recurrence matched
both decisions in 218/319 trials and the installed worker in 135.

All 349 method orders separated by at least 1.25× on both CPUs
were right. At 1.10×, 434/450 were right. Of 78 pairs within 1.10×
on both, seven received a speedup of at least 1.50×. The
[threshold report](GAPS.md) counts these disagreements separately.
Among 319 inputs with four builds the first estimate found the best
build in 61/66 clear worker comparisons. In the two new applications
the candidate matched all 18 clear method orders but only 9/24 speed
ratios and 16/48 durations to within a factor of 1.30 on both CPUs.
A correct order does not fix a time limit.
