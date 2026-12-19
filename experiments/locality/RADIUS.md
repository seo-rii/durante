# Point pairs within a radius

How do two equivalent comparisons behave when one computes a square
root for every pair? Ordering the same points differently changes the
sequence of distances and leaves the answer and the pair count fixed.

## Problem

The first line contains two integers N and R. The next N lines each
contain integer coordinates X and Y. Count the unordered pairs of
distinct input indices whose Euclidean distance is at most R. Print
the count followed by LF. Repeated points are allowed. The bounds are
1 ≤ N ≤ 4096, 0 ≤ R ≤ 3,000,000 and |X|, |Y| ≤ 1,000,000.

For the following input the answer is 3. The first and last points
coincide. Both lie exactly five units from the second point.

```text
4 5
0 0
3 4
-8 0
0 0
```

## Implementations

Both variants of [radius.cpp](radius.cpp) loop over all N(N−1)/2 pairs
and form the squared distance S using binary64 coordinates. The first
tests `std::sqrt(S) <= R`. The second tests `S <= R * R` with the
radius stored as a double.

S is at most 8 × 10¹², and R² is at most 9 × 10¹². The coordinates,
differences, products and sums are all exactly representable integers.
If S > R² then √S − R = (S − R) / (√S + R) ≥ 1 / 6,000,000. This
exceeds one binary64 spacing even at 3,000,000, where that spacing
is 2⁻³¹. Equality has an exact integer root. The two tests therefore
agree under correctly rounded square root. The maximum count is
8,386,560 and fits in a signed 32-bit integer.

The static C++20 builds use `-O2`. Inspection of `main` using
`objdump -d --disassemble=main` showed these differences locally.

| Compiler | Square root loop | Squared distance loop |
| --- | --- | --- |
| GCC 12.2 | Scalar operations and a call to `__sqrt` per pair | Scalar comparison |
| Clang 21.0 | Packed `sqrtpd` with a scalar `sqrtsd` tail | Packed comparison with a scalar tail |

The method comparison includes the effects of generated calls,
vectorization and register use. It measures a complete implementation.

## Inputs and independent counts

The [generator](radius.py) centers a rectangular lattice on the origin
with 30,000 units between neighbors. The two radii span 5 and 25 steps.
Both include exact diagonal boundary pairs, with offsets (3, 4) and
(24, 7) respectively. Each point list appears in row order and in a
permutation from Python `Random(0xA45C312B ^ N).shuffle`. The permutation
is the same at both radii. All four inputs of a given size have the
same byte length.

| Width × height | Points | Pairs tested | Within 150,000 | Within 750,000 |
| --- | ---: | ---: | ---: | ---: |
| 32 × 24 | 768 | 294,528 | 26,016 | 268,042 |
| 64 × 32 | 2,048 | 2,096,128 | 73,736 | 1,106,210 |
| 64 × 64 | 4,096 | 8,386,560 | 152,872 | 2,780,290 |

The Python oracle runs in O(width) time. For each possible horizontal
gap d, an integer square root gives the largest allowed vertical gap k
in steps, capped at height − 1. Each positive vertical offset j occurs
height − j times for a given column pair. Sum over 1 through k using
a triangular number. For distinct columns, include negative offsets
and the zero offset as well. There are width − d possible starting
columns. When d is zero, counting only positive vertical offsets
excludes self-pairs and counts each pair once.

The [tests](test_radius.py) compare the oracle to integer enumeration
on small grids and both 768-point inputs in row order. They also run
the four binaries on arbitrary points, including duplicates, exact
boundaries and a squared distance just one above 2,000,000².

```sh
python3 -B -m unittest experiments.locality.test_radius
```

The [four-build schedule](TRIALS.md) uses 12 inputs and 48 combinations
of executable and input. The two cores together give 768 native and
384 metered launches. Compare 24 squared / square root ratios, 24
shuffle / rows, 24 large / small radius, 32 adjacent sizes and 24
Clang / GCC at the same method and input.
