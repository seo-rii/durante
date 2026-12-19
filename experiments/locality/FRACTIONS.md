# Comparing combined win rates

How much does replacing two divisions with two integer products change
the cost of a pairwise comparison? These programs compare rates that
depend on both rounds. A table of individual round percentages cannot
answer the question.

## Problem

The first line contains an integer N from 1 to 4096. The next N lines
each give four integers, wins and games for team A followed by wins
and games for team B. Each team played between 1 and 10,000,000 games
per round and won between zero and all of those games.

Count unordered pairs of distinct round indices where team B has a
strictly higher combined win rate than team A. Combine rounds by adding
wins and games separately before dividing. Ties contribute zero. Print
the count followed by LF.

```text
2
8 10 70 100
3 100 0 1
```

The answer is 1. Team B trails in each round, yet its combined rate
70/101 exceeds team A's 11/110.

## Equivalent implementations

Both versions of [fractions.cpp](fractions.cpp) visit all N(N−1)/2
pairs. Write a/b and c/d for the combined rates of A and B.
The `divide` build uses binary64 and compares c/d > a/b. The
`cross` build uses signed 64-bit integers and compares cb > ad.

All four sums are integers between zero and 20,000,000 and are exactly
representable in binary64. Both denominators are positive. Each product
is at most 4 × 10¹⁴, safely below 2⁶³. The largest answer is 8,386,560,
which fits in a signed 32-bit integer.

Distinct rates differ by |cb − ad| / (bd) ≥ 1 / (4 × 10¹⁴). This is
greater than 2⁻⁵³, the largest spacing between adjacent binary64 numbers
in [0, 1]. Each correctly rounded division has at most half that spacing
of error. The order of distinct rates therefore survives rounding, and
equal exact rates round identically.

The C++20 builds use `-O2 -static` and 32 bytes per round in both
methods. Locally, `objdump -d --disassemble=main` showed two scalar
`divsd` instructions per pair with GCC 12.2 and packed `divpd`
instructions with Clang 21.0. Both cross-product loops use integer
`imul`. The comparison includes the compiler's packing and instruction
scheduling decisions.

## Data and independent answers

For each size, the [generator](fraction_pairs.py) creates 15 equal blocks
numbered −7 through 7. Each round has W wins for A and W + e wins
for B. Both teams have L losses. W is drawn uniformly from 4,000,000
through 5,999,999. The two distributions use the same W sequence.

| Distribution | Extra wins e for block k | Losses L per team |
| --- | --- | --- |
| Near | k | 1 except for one perfect round in block 0 |
| Wide | 250,000 k | Uniform from 1,000,000 through 1,999,999 |

The generator uses Python `Random(0xD704E693 ^ N)` to draw W and the
wide loss count for each round. Both distributions consume both draws.
The ordered input follows block order. Shuffling after generation
therefore applies the same permutation to both distributions. Every
number in a round has seven digits. All four inputs at a fixed N have
the same length and the same answer.

For a pair, write E for its total extra wins and T for its total losses
per team. Then cb − ad = ET. Every pair has T > 0, so B wins exactly
when the block numbers sum to a positive value. In the near data, the
perfect round paired with either adjacent block gives cb − ad = ±1.
In the wide data, every nonzero difference in rates is at least 0.00125.

Let m = N/15. Opposite blocks give 7m² ties. Block zero contributes
another m(m−1)/2. Negating both block numbers exchanges wins and losses,
so B wins exactly half of the remaining pairs. This gives the oracle
without evaluating any fractions or looping over pairs.

| N | Bytes | Pairs | Ties | Answer |
| ---: | ---: | ---: | ---: | ---: |
| 1,440 | 46,085 | 1,036,080 | 69,072 | 483,504 |
| 2,880 | 92,165 | 4,145,760 | 276,384 | 1,934,688 |
| 4,080 | 130,565 | 8,321,160 | 554,744 | 3,883,208 |

The [tests](test_fractions.py) enumerate both 1,440-round distributions,
check the larger constructions and run all four binaries on all 12
inputs. Additional examples use arbitrary records with independent loss
counts, equal rates, nearly equal rates at the largest denominators and
the maximum answer. Small examples use Python's exact `Fraction` type.

```sh
python3 -B -m unittest experiments.locality.test_fractions
```

The [four-build schedule](TRIALS.md) covers 48 executable and input
combinations. It compares 24 cross / divide ratios, 24 shuffle / ordered,
24 wide / near and 32 adjacent sizes.
