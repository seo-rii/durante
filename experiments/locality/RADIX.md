# Sorting unsigned keys

Both methods sort the same sequence. A library comparison sort follows
data-dependent partitions. A byte radix sort makes repeated scans and
writes to up to 256 positions that advance independently. How does the
measured difference change as the arrays grow?

## Problem

Read two unsigned decimal integers N and S with 1 ≤ N ≤ 1,048,576
and 0 ≤ S < 2⁶⁴. Set the state to S. For each of N keys, first update
the state to (6,364,136,223,846,793,005 × state + 1,442,695,040,888,963,407)
modulo 2⁶⁴. The key is the upper 32 bits of the updated state.

Sort the keys in ascending unsigned order, keeping duplicates. Multiply
each key by its one-based position in that order. Print the sum of
these products modulo 2⁶⁴ as an unsigned decimal integer and a newline.

For input `5 0`, the sorted keys are 335903614, 436792849, 1647660250,
1723210473 and 2599843874. The result is `26044531324`.

## Implementations and checks

* The `comparison` builds use [C++20](radix.cpp) `std::sort` and
  [Rust 2024](radix.rs) `sort_unstable`.
* The `byte` builds sort by one byte per pass, from least to most
  significant. Each pass counts the 256 digits, converts counts to
  starting positions and places the keys in encounter order. Preserving
  that order within each bucket keeps earlier bytes sorted. The two
  arrays exchange roles after each pass.

The [oracle](radix.py) uses Python's sort and sums all products in
unbounded integers before taking the remainder. The [tests](test_radix.py)
also sum the maximum over all pairs of positions, including each
diagonal once. A key of sorted rank i contributes to i such pairs.
This gives a direct check on small inputs without sorting. Tests cover
byte boundaries, the transition across 2³¹, ties, 64-bit wraparound
and malformed input. Run them from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_radix
```

## Registered comparisons

The [inputs](radix-inputs.json.gz) use seed 12,534,521,916,725,227,947
for N of 4,096, 16,384, 65,536, 262,144 and 1,048,576. Each sequence
is a prefix of the next. The key array ranges from 16 KiB to 4 MiB.
The byte method allocates a second array of the same size plus a
256-entry table. With 262,144 keys, twelve adjacent pairs compare
equal after sorting and the sum lies between 5 × 2⁶⁴ and 6 × 2⁶⁴.

The 20 executable and input pairs provide ten comparisons between
methods at fixed compiler and N, and sixteen between adjacent sizes
at fixed build. The [isolated timer](TRIAL_CLOCK.md) covers the whole
program, including key generation, allocation, sorting, the checksum,
output and cleanup. The library algorithms, generated branches and
memory access patterns can all affect the observed costs.
