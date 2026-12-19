# Counting inversions with ties

Can a single estimate distinguish the effect of shuffling ranks from
changing the number of distinct ranks? How often does it identify the
faster of two solutions for the same input?

## Problem

Given n integer ranks, count pairs of positions i < j where the rank
at i is strictly greater than the rank at j. Equal ranks never count.
Read n followed by n ranks as little-endian unsigned 32-bit words.
Require 1 ≤ n ≤ 262,144 and 1 ≤ rank ≤ n. Print the exact unsigned
decimal count and a newline. A decreasing permutation at the maximum
size has 34,359,607,296 inversions.

## Algorithms and answers

Build [ranking.cpp](ranking.cpp) with GCC and Clang at `-O2 -static`.
Both programs read the whole list, check the bounds and accumulate
counts in 64 bits.

* **Merge** combines adjacent runs of equal nominal width, doubling
  the width after each pass. Whenever the right run wins a comparison,
  add the number of ranks remaining on the left. Ties go to the left.
  The code visits every pass even for already ordered runs.
* **Fenwick** scans from right to left. For rank x, query the frequency
  of ranks 1 through x − 1 in the suffix, then increment the frequency
  of x. Allocate the tree for n ranks on every input.

The [generator](ranking.py) subtracts one from each rank, then counts
inversions by the highest bit where the two ranks differ. At each bit,
scan left to right. For each zero, add the number of preceding ones
with the same higher bits. Each inversion contributes at exactly one
bit. The [tests](test_ranking.py) compare this count with explicit
pairs, including all rank lists through size five, and check a result
above the unsigned 32-bit range. Registration checks all four
executables against the generated answers.

## Inputs

Use n = 16,384, 65,536 and 262,144. Start a Python `Random` generator
with 0x129ac08d XOR n. Draw n − 4 ranks uniformly with replacement
from 1 through n and include two occurrences each of 1 and n. Sort
the full list and use this same multiset in all four orders.

* **Sorted** retains ascending order.
* **Nearly** swaps n / 64 disjoint pairs. Draw n / 32 positions
  without replacement and pair consecutive draws. A swap of equal
  ranks leaves both positions unchanged.
* **Reverse** reverses the sorted list.
* **Random** shuffles the sorted list. Both randomized orders start
  with the generator state immediately after drawing the ranks.

Use each ordered list directly for the **wide** domain. For the
**limited** domain, replace every rank x at its original position by
1 + floor(64(x − 1) / n). This introduces ties and concentrates
Fenwick queries on 64 ranks. Updates still visit the upper tree.
The domain comparison changes both the memory accesses and the tie
rate. It cannot isolate their separate effects.

## Measurement

Follow the [four-build protocol](TRIALS.md) with fixed v15 prices.
The 24 inputs and four executables give 96 combinations, 1,536 native
and 768 metered runs. Keep all sizes and all orders. Report 48 method
ratios (Fenwick / merge), 72 order ratios (each other order / sorted),
48 domain ratios (limited / wide) and 64 size ratios (next / previous).
Show method choice by compiler and order effects by build separately.
For the first-run comparison, judge the first native reading and the
first estimate against the median of the seven later native readings
on each core.
