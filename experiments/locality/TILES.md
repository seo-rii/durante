# Largest square sum under transposition

A transposed grid has exactly the same candidate squares and sums,
with coordinates exchanged. This lets us change the access pattern
and the storage needed for one row while preserving the right answer.

## Problem

The first line contains three integers H, W and K. Each of the next H
lines contains W decimal digits without spaces. Find the largest sum
inside any contiguous K by K square. Print the sum followed by LF.
Both dimensions are in [1, 4096], H × W is at most 1,048,576 and
1 ≤ K ≤ min(H, W, 64). For instance, the square in the bottom right
of this grid has sum 36.

```text
3 3 2
000
099
099
```

## Two solutions and an independent answer

[tiles.cpp](tiles.cpp) builds with GCC and Clang at `-O2 -static`.
All four executables receive identical ASCII input for each sample.

* Prefix sums store the sum above and to the left of each grid
  intersection, then visit every possible square using four corners.
  The table contains (H + 1)(W + 1) integers. Even the whole grid sums
  to at most 9,437,184.
* The rolling version keeps the last K rows of digits in a ring.
  Each input row replaces the oldest row and updates W column totals.
  Once the ring fills, a sliding sum of K adjacent column totals gives
  every square ending at the current row. Storage includes KW bytes
  for digits and W integers for column totals.

Both algorithms take O(HW) time. The [Python oracle](tiles.py) packs
each row into an integer, with the first digit in its least significant
16 bits. It sums each set of K rows and multiplies the packed result by
an integer with K consecutive base-65,536 digits equal to one. Product
digits at zero-based positions K − 1 through W − 1 are exactly the square
sums. No coefficient exceeds 9 × 64² = 36,864, so no carry crosses
positions. The [tests](test_tiles.py) compare this oracle with brute
force for all 512 grids of size 3 by 3 over {0, 9} at every square size.
They also run small independent cases on the four executables.

## Fixed comparisons

Each n in {256, 512, 1024} gives n² cells. The wide grid has n / 4
rows and 4n columns. Row i, starting at zero, uses Python
`Random(0x71E58C03 + i).choices` on the ten ASCII digits. Each smaller
wide grid is the top-left rectangle of the next. The tall layout is
the exact transpose. Each layout uses K = 8 and 64. At the smallest
size the larger square fills the short dimension, covering the case
where only one row or column of answers is possible.

The [four-build schedule](TRIALS.md) covers 12 inputs and 48 combinations
of input and executable. The two cores together yield 768 native and
384 metered launches. Compare 24 rolling / prefix ratios, 24 tall / wide,
24 K = 64 / K = 8 and 32 adjacent grid sizes. The 24 Clang / GCC ratios
hold method and input fixed.
