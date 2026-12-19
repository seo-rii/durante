# Increasing subsequences ending at each observation

Given a stream of ranks, find the longest strictly increasing
subsequence ending at each position. A subsequence may skip observations
and must preserve their order. Two equal ranks cannot extend one another.

The earlier [solver pairs](README.md#comparing-implementations-on-equal-inputs)
ask for the overall length on pseudorandom ranks. Here every endpoint
contributes to the answer. Each ordered and shuffled pair contains
exactly the same number of occurrences of each rank. This checks how
the order of a fixed multiset changes the relative cost of binary
search and prefix maxima in both languages.

## Problem

Read four unsigned decimal integers N, K, S and P.

- N is the stream length, a power of two from 1 to 1,048,576.
- K is the number of ranks, a power of two from 1 to min(N, 65,536).
- S is a seed from 0 to 4,294,967,295.
- P selects ordered ranks (0) or shuffled ranks (1).

For each position i from 0 through N − 1, choose slot i if P is 0.
For P equal to 1, use this permutation of the same slots.

```text
x = (0x7feb352d × i + S) mod N
slot = ((x XOR (x >> 10)) × 0x846ca68b) mod N
```

The rank at position i is the integer quotient of its slot by N / K.
Both multipliers are odd, so each has a multiplicative inverse modulo a
power of two. The XOR shift is its own inverse on at most 20 bits.
Consequently each rank occurs exactly N / K times in either order.

Let L[i] be one plus the largest L[j] with j < i and rank[j] < rank[i].
An empty maximum is zero. Print three space-separated integers followed
by a newline.

1. The largest L[i] in the stream.
2. The number of positions at which L[i] reaches that maximum.
3. The sum of (i + 1) × L[i] over all positions.

L[i] is at most K, so the sum is at most K × N × (N + 1) / 2 and fits
in a 64-bit unsigned integer. In the example `8 4 3 1`, the ranks are
0, 0, 3, 3, 2, 2, 1, 1. The endpoint lengths are 1, 1, 2, 2, 2, 2, 2, 2.
The output is `2 6 69`.

## Implementations and reference

The [C++20](tails.cpp) and [Rust 2024](tails.rs) programs generate one
rank at a time. Each language has two builds.

* **Search** keeps the least possible final rank of any increasing
  subsequence for each attainable length. It locates the first tail
  at least as large as the incoming rank. Its one-based position gives
  the new length. The program replaces that tail or appends a new one
  if the incoming rank exceeds them all.
* **Fenwick** keeps prefix maxima over ranks. An incoming rank v
  queries the first v entries, covering ranks 0 through v − 1, then
  publishes the new length at one-based index v + 1.

Both methods use O(K) storage. The search depth depends on the number
of lengths attained so far. The Fenwick tree traverses the same number
of entries across a complete stream in either order because each
rank has the same frequency.

The [Python reference](tails.py) sums consecutive groups directly in
the ordered case. In the shuffled case it inverts the permutation
and processes positions by ascending rank. Within each rank it visits
positions in descending order. Thus a subsequence of increasing
positions in this traversal must have strictly increasing ranks.
For each length the reference tracks the earliest possible ending
position. The [tests](test_tails.py) enumerate all nonempty subsets
for tiny streams, including every seed residue and rank count at
lengths 1, 2, 4 and 8. They also check the four builds, invalid
requests, frequencies, answers and schedule.

## Fixed inputs

The study fixes K at 32,768 and S at 1,657,262,675. Each cell gives
the maximum length, number of endpoints attaining it and checksum.

| N | Copies per rank | Ordered | Shuffled |
| ---: | ---: | --- | --- |
| 65,536 | 2 | `32768 2 46914106736640` | `467 2 552475524636` |
| 262,144 | 8 | `32768 8 750619265138688` | `976 1 18129941014260` |
| 1,048,576 | 32 | `32768 32 12009882471628800` | `1961 3 577801525059785` |

Four builds and six requests yield 24 executable and input pairs,
12 method comparisons, 12 order comparisons and 16 adjacent size
comparisons. The [schedule](walk_measure.py) uses eight native
launches and two per client on each CPU for every pair. Measurements
include generation, data structure updates and output. The worker
uses the same eight limits from 16 to 2,048 ms for each request.

## First acquisition

[Recurrence](RECURRENCE.md) chose the faster algorithm for all six
clear worker comparisons. Nine of 24 durations and three of 12
method ratios agreed within 1.30× on both worker CPUs. A compiler
change can reverse the preferred algorithm. Of six clear compiler
comparisons the meter chose the faster build four times.

On 1,048,576 shuffled values, GCC binary search took 51.00 and
57.22 ms natively. The Fenwick tree took 37.48 and 48.18 ms.
The first direct estimates on CPU 0 were 48.97 and 69.24 ms, which
reverses this order. On CPU 2 the native gap was below 25%, so the
six clear comparisons do not capture this error. On the same input
Rust binary search won on both CPUs and the meter agreed.
