# Count subarrays under a limit

## Question

Can an ordinary estimate predict which solution is faster when the
sequence of successful comparisons repeats after an odd number of
positions? Compare with an array whose comparison sequence has no
shorter tiling period. Keep the exact histogram of values, counts
of true and false comparisons, transition count, run lengths on both
sides, and the answer fixed across these tests. Check sorted inputs
separately. Freeze the [sources, binaries and inputs](streak-inputs.json.gz)
before measurements or inspection of generated machine code. Fix the
two clients, runtime settings and ordinary prices before timing.

## Problem and solutions

For each limit t, count nonempty contiguous subarrays with maximum
at most t. Sum the counts over all limits and print the result in
decimal with a newline. Read two unsigned little-endian 32-bit words
n and q, followed by n unsigned bytes for the values and q unsigned
bytes for the limits.

For example, on [1, 3, 2, 2] at limit 2, the first element and the
last two form qualifying runs of length 1 and 2. There are three valid
singletons and one valid pair. At limit 3 all ten intervals qualify,
so the two queries together give 14.

Compile [both C++20 solutions](streak.cpp) with GCC and Clang using
`-O2 -static`. Both visit the entire array for each limit.

* **Endpoints** keeps the length of the qualifying suffix at every
  position. Extend the length by one on success or clear it on
  failure, then add it to the answer.
* **Segments** remembers the index following the previous failure.
  When another failure occurs, let k be the intervening length and
  add k(k + 1)/2. Include the final run after the loop. The conditional
  multiplication and update give the compiler a reason to retain a
  branch. Either compiler can transform either solution. The source
  alone does not establish the instructions used.

The input checks require positive n and q and at most 2²⁴ visits.
Even if every interval qualifies, the sum qn(n + 1)/2 fits in 64 bits.

## Inputs and verification

| Values n | Limits q | Visits |
| ---: | ---: | ---: |
| 3,483 | 3,600 | 12,538,800 |
| 69,660 | 180 | 12,538,800 |
| 12,538,800 | 1 | 12,538,800 |

Each array contains every multiple of six from 0 to 252 exactly n/43
times. Cycle through limits from 120 to 125, starting at 120. The same
21 of the 43 values qualify on every pass. All seven orders have the
same multiset at a given size.

* Use ascending and descending order as controls. There is a single
  qualifying run with one boundary inside the array.
* Build comparison sequences with periods 43, 129, 387 and 1,161.
  For each period P, take P/43 copies of the qualifying run lengths
  (1, 1, 1, 1, 1, 2, 2, 2, 3, 3, 4) and the same number of copies
  of the failing lengths (1, 1, 1, 1, 1, 2, 2, 2, 3, 3, 5). Shuffle
  the qualifying list and then the failing list with a generator
  seeded by 0xaa207951 XOR P. Alternate failing and qualifying runs,
  cycling in ascending order through the values on each side. Tile
  this block n/P times.
* For the mixed array use the same construction with P = n. It has
  no shorter tiling period within one pass. For smaller arrays the
  full sequence repeats at the next query. Only the largest array
  is scanned once. Repeated scans and different input costs can affect
  comparisons across sizes.

The generator sums the triangular numbers of the planned qualifying
lengths. The [independent checks](test_streak.py) start with all
intervals and subtract those containing a failure. If the first
failing index in an interval is i and the previous failing index in
the array is j (initially −1), there are (i − j)(n − i) such intervals.
Verify this rule by enumeration of every Boolean array up to length
eight. Check each real input's histogram, limit sequence, result and
period. For the periodic and mixed arrays, also verify every run
length histogram. Registration checks all 84 solver and input pairs
against the expected answers.

## Measurement and scoring

Follow the [shared protocol](walk_measure.py) with ASLR and file
input. Count startup, allocation, input, computation, output and
cleanup. On each of CPU 0 and CPU 2 run every combination natively
eight times, rotating the input order between rounds. Keep the four
builds together in a Williams square and its reverse per input. Each
build occupies each position twice and each ordered neighboring pair
appears twice. Then run each client twice with alternating first
positions. Reverse the orders on CPU 2. This gives 1,344 native and
672 metered launches.

Report 84 absolute times, 42 ratios of segments to endpoints, 48 of
mixed to periodic, 12 of mixed to ascending and 12 of descending to
ascending. Break down solution comparisons by compiler and period
comparisons by period, build and size. Use both predictions for cost
and repeatability. Compare only the first estimate per core with the
native CPU median. Require a factor within 1.30 on both cores. Score
stable order when native ranges are disjoint in the same direction
on both cores. At 2× and 4×, count detection and correct classification
below the cutoff separately. For the choice of solution compare both
the first native reading and the first prediction against the same
later seven native readings on each core.

Replay with `python3 -B -m experiments.locality.streak` from the
repository root. Append `--register` and a fresh path to recreate
the registration. Verify the inputs, oracle, contrasts and schedule
with `python3 -B -m unittest experiments.locality.test_streak experiments.locality.test_walk_measure`.

## Frozen outcome

Both control and `COMBINED` gave these scores on 84 combinations
in [2,016 launches](streak.json.gz) using the [shared protocol](TRIALS.md).

| Comparison | Ratio within factor 1.30 | Stable order | At least 2× | Kept below 2× |
| --- | ---: | ---: | ---: | ---: |
| Segments / endpoints | 16/42 | 7/9 | 2/2 | 28/40 |
| Mixed / four shorter periods | 31/48 | 23/28 | 16/24 | 24/24 |
| Mixed / ascending | 7/12 | 6/6 | 6/6 | 6/6 |
| Descending / ascending | 12/12 | 0/0 | 0/0 | 12/12 |

Absolute times were within factor 1.30 in 27/84 cases. Median
worst-core factor was 1.44. Against the later seven readings the
first CPU readings got 37/41 agreed method orders and 40/42 ratios,
both clients 24/41 and 17/42. CPU cost for 336 metered launches per
arm was 23.682 and 24.263 s (+2.5%).

All eight missed 2× period changes came from Clang's segment code.
With 69,660 elements, period 43 took 9.7 and 9.5 ms, the mixed order
43.0 and 42.5 ms. The candidate gave 25.4 and 25.8 ms on CPU 0.
That build processes two comparisons per loop, with separate branch
sites. Clang's endpoint loop instead uses four conditional updates.
The estimate for it stayed near 5.1 ms on this size where native
times were about 11 ms.
