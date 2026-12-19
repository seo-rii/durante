# Reconstruct a painted canvas

A painter overlays rectangles on an N by N canvas. How much does
the time to recover every cell's coverage depend on the distance
between rows and the order of the prefix sums?

## Problem

Read four unsigned decimal integers `N K P S`. The side length N is
1 through 2,048. The number K of rectangles is 0 through 1,024.
P is either 0 or 1. Store each logical row of N signed 32-bit cells
in N + P words. The extra word, if present, stays zero throughout.
S is the initial state of an unsigned 32-bit generator.

For each rectangle generate four coordinates in the order y₀, y₁,
x₀, x₁. To generate a coordinate, first replace S with
(1,664,525 × S + 1,013,904,223) mod 2³². Return ⌊S / 65,536⌋ mod N.
Paint all cells between the two row coordinates and the two column
coordinates, including both ends. Number rows and columns from zero.
Each rectangle adds one to every cell it paints. Overlaps count
with multiplicity.

For cell (y, x) with final coverage c, accumulate c² and
(1 + yN + x) × c. Print the two totals in that order, separated by
a space and followed by a newline. The position weight always uses
the logical row length. For input `3 2 0 0` the rightmost column has
counts 1, 2, 1 and every other cell stays empty. Print `6 24`.

## Solvers

The [C++](canvas.cpp) and [Rust](canvas.rs) programs use a difference
array. For the half-open rectangle [t, b) × [l, r), add one at (t, l)
and (b, r), and subtract one at (t, r) and (b, l). Ignore corners
outside the logical canvas. A zero row precedes the canvas.

* **Split** first accumulates each row from left to right. Then
  traverse each column from top to bottom, replacing each entry with
  the running column sum.
* **Fused** takes the horizontal running sum and immediately adds
  the already reconstructed value one row above. Store the result
  without changing the horizontal running sum.

Both perform two prefix additions per cell and finish with the same
row-major checksum pass. The split method stores intermediate values
and revisits them at a stride of 4(N + P) bytes. The fused method
reads the preceding row in column order as it writes the current
row from left to right. Both use O(K + N²) time and O(N²) memory.
Partial differences and sums have magnitude at most K. The two
totals are at most N²K² and K × N²(N² + 1)/2, each below 2⁶⁴.

## Independent answers

The [oracle](canvas.py) works only with rectangle coordinates.
Each rectangle adds its area to the first total. Each unordered
pair of rectangles adds twice its intersection area. A cell covered
c times thus contributes c + 2 × c(c − 1)/2 = c². For the second
total, multiply each rectangle's area by the mean of the one-based
row-major positions at opposite corners. The [tests](test_canvas.py)
also paint small grids one cell at a time.

## Registered cases

K = 1,024 and S = 608,135,816. At each side length the packed
and padded inputs generate the same rectangles and checksums.

| Side | Packed stride | Padded stride | Square total | Position total |
| ---: | ---: | ---: | ---: | ---: |
| 128 | 512 B | 516 B | 317,786,209 | 16,078,050,798 |
| 512 | 2,048 B | 2,052 B | 5,139,497,283 | 3,958,244,352,443 |
| 2,048 | 8,192 B | 8,196 B | 84,245,858,653 | 1,060,973,580,413,877 |

Four builds and six inputs give 12 method pairs, 12 layout pairs
and 16 adjacent size pairs. The [schedule](walk_measure.py) includes
eight native runs and two per client on each CPU for each case.

Run the tests and replay the registered capture from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_canvas
python3 -B -m experiments.locality.canvas
```

## First measurement with [Branches](BRANCHES.md)

The [worker](TRIAL_LIMITS.md) separated five method pairs by at
least 25% on both CPUs. Branches got all five orders and only five
of the 12 speed ratios within a factor of 1.30 on both cores. Two
of 24 durations met that bound. Separate [direct runs](TRIAL_CLOCK.md)
gave 5/5 clear orders, 7/12 ratios and 5/24 durations.

The table gives the two later worker means and the first estimate
for the GCC builds with a side of 2,048. Both first estimates agree
at this precision. Times are in milliseconds.

| Method | Padding | CPU 0 | CPU 2 | Branches |
| --- | --- | ---: | ---: | ---: |
| Split | No | 64.552 | 56.845 | 10.424 |
| Split | Yes | 28.692 | 33.452 | 10.442 |
| Fused | No | 17.637 | 16.008 | 9.279 |
| Fused | Yes | 12.283 | 13.518 | 9.291 |

The packed split pass costs 3.55–3.66 times the fused pass on the
two CPUs. The device gives only 1.12× and barely changes with
padding. The [read-only filter](SCREENS.md) therefore does not
establish the same sensitivity for an in-place column update.
