# Vectorization controls for range products

## Question

Can one ordinary estimate follow the relative costs of a widening
multiply, an unsigned comparison and a data-dependent choice? Check
each compiler with its usual optimizations and with automatic
vectorization disabled. Freeze [the registration](products-inputs.json.gz)
before collecting timings or inspecting generated machine code.
Keep the two clients, runtime settings and prices fixed throughout.

## Problem

Read unsigned little-endian 32-bit words. The header gives mode, n
and query count q. Two vectors x and y of n words follow, then q
zero-based half-open ranges [left, right). Sum the specified terms
in each range, then multiply each range sum by its one-based query
number. Print the sum of those products modulo 2⁶⁴ in decimal with a
newline. Widen to unsigned 64 bits before multiplying.

| Mode | Name | Term for index i |
| ---: | --- | --- |
| 0 | dot | xᵢ × yᵢ |
| 1 | branch | If xᵢ > yᵢ, add (xᵢ − yᵢ) × yᵢ |
| 2 | mask | max(xᵢ − yᵢ, 0) × yᵢ using an unsigned mask |
| 3 | gap | max(xᵢ − yᵢ, 0) using the same mask |

The mask is the 32-bit unsigned negation of the comparison result.
It clears the wrapped difference when xᵢ ≤ yᵢ. Modes 1 and 2 always
agree. Mode 3 removes the per-element multiplication. The single
weighting multiplication per query is common to every mode.

For example, for x = [3, 1, 4], y = [2, 5, 4] and queries [0, 2)
and [1, 3), the dot products are 11 and 21, giving 53. Only the
first index has a positive difference, so the two conditional
products both give 2 and the unweighted gap gives 1.

## Controls

Use the [same direct range loops](products.cpp) in every build.
Select the mode at runtime outside the element loops. Compile as
C++20 at `-O2 -static` with GCC and Clang. Compare the usual build
with one additional build per compiler disabling the loop and SLP
vectorizers. Use `-fno-tree-loop-vectorize -fno-tree-slp-vectorize`
for GCC and `-fno-vectorize -fno-slp-vectorize` for Clang. Leave other
optimizations alone. Keep all four builds even if two produce similar
loops. These flags cannot by themselves establish which instructions
execute. The compilers can still transform branches, unroll loops or
use different register allocations.

| Elements per vector | Combined vector bytes | Passes | Queries |
| ---: | ---: | ---: | ---: |
| 3,072 | 24 KiB | 6,144 | 12,288 |
| 49,152 | 384 KiB | 384 | 768 |
| 393,216 | 3 MiB | 48 | 96 |

* Every pass visits all n pairs with two adjacent queries. Draw a
  split point in the middle half, inclusive, at a multiple of 16.
  Submit [0, split) followed by [split, n). Each run visits 18,874,368
  pairs. Keep the query list fixed across modes and densities at the
  same size. The variable range endpoints keep the inner reductions
  simple without requiring an extra transformation per element.
* Seed the generator with 0xf26143b9 XOR n. After drawing the splits,
  shuffle the roles 0 through 15 independently inside each 16-element
  block. Give each position a pair of 32-bit values. Include zero,
  equal operands and the maximum unsigned value. Role 15 is a tie.
* In the sparse layout put the larger number first for role 0. In the
  dense layout do so for roles 0 through 7. Every range has exactly
  1/16 or 8/16 of the positions active. The two layouts differ only
  by swapping operands at selected positions. Every individual dot
  product term stays the same. For a given layout only the mode word
  differs between the four questions.

## Verification and scoring

Compute the expected answers by folding query weights into each
16-element block. With R passes, every index gets at least the sum
of the first R odd integers, R². Each split at or before the block
adds one because the second query has the next ordinal. Multiply the
terms by this weight and reduce at the end. The [independent checks](test_products.py)
instead use modular prefix sums over the supplied vectors and subtract
the prefix at each actual left endpoint from that at its right
endpoint. Check the prefix oracle against direct enumeration with
overflows. Verify all inputs, ties, swaps, query coverage and answers.
Registration checks every executable against all 24 expected outputs.

Use the [shared protocol](walk_measure.py) on CPU 0 and CPU 2 with
ASLR and file input. Include startup, allocation, parsing, output
and cleanup. Run each combination natively eight times per core.
Rotate input order between rounds and keep the four builds adjacent
in a Williams square and its reverse. Every build occupies each
position twice and every ordered neighboring pair occurs twice per
input. Run each client twice per core with exchanged first positions.
Reverse the orders on CPU 2. This gives 1,536 native and 768 metered
launches.

Report 96 absolute times and 48 ratios of vectorization off to the
usual build. Split those ratios by compiler, mode and their cross.
Also report 24 ratios each of mask to branch, mask to gap and mask
to dot. Keep the 48 dense / sparse comparisons and their breakdown
by mode separate. Only the first prediction per core counts for
accuracy, with both used for cost and repeatability. Use native CPU
medians and require a factor within 1.30 on both cores for a hit.
A stable ordering requires disjoint native ranges in the same
direction on both cores. Classify 2× and 4× differences separately,
including correct classification below the threshold. For the
vectorization comparison score the first native reading and the
first prediction against the same later seven native readings.

From the repository root use `python3 -B -m experiments.locality.products`
to replay the archive. Append `--register` and a fresh path to
rebuild the registration. Run
`python3 -B -m unittest experiments.locality.test_products experiments.locality.test_walk_measure` to check
the inputs, oracle, comparisons and schedule.

## Frozen outcome

The [2,304 launches](products.json.gz) use the [shared protocol](TRIALS.md)
for 96 combinations. Cells show control → `COMBINED` when scores differ.

| Comparison | Ratio within factor 1.30 | Stable order | At least 2× | Kept below 2× |
| --- | ---: | ---: | ---: | ---: |
| Vectorization off / default | 45 → 36 of 48 | 1/1 | 0/0 | 48/48 |
| Mask / branch | 17 → 15 of 24 | 5 → 4 of 5 | 4 → 0 of 4 | 18 → 20 of 20 |
| Mask / gap | 16 → 15 of 24 | 2/2 | 0/0 | 24/24 |
| Mask / dot | 16/24 | 12/12 | 0/0 | 24 → 16 of 24 |
| Half / one sixteenth | 42/48 | 4/4 | 0/4 | 44/44 |

The absolute count within 1.30 improved from 25 to 59 of 96.
The median worst-core factor fell from 1.39 to 1.26. The method
ratio count for GCC stayed at 21/24. Clang fell from 24 to 15 of 24.
Against later native readings, 40/48 setting pairs had an agreed
order. Both clients got 35/40, the first CPU readings 27/40. For
ratios the control got 46/48, candidate 37/48 and first CPU 44/48.
CPU cost for 384 metered launches per arm was 27.569 and 27.852 s
(+1.0%).

At n = 49,152 with half the products active, the default GCC branch
form took 73.0 and 73.2 ms. The mask took 21.9 and 23.0 ms. On
CPU 0 the branch estimate stayed near 28.9 ms and the mask estimate
increased from 12.9 to 20.9 ms. Fixing only the faster arm can
lose a previously correct slowdown label. Clang generated packed
instructions or conditional moves for these two loops.
