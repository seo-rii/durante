# Static range minima

A sparse table does more preprocessing to answer each query with two
loads. An iterative segment tree visits a variable number of nodes.
Does their relative cost follow the query order and the size of the
array, including the time spent building the data structure?

## Problem and solvers

The input is a file of little-endian unsigned 32-bit integers. The first
two give the array length n (1 to 524,288) and query count q (1 to
250,000). Then come the n values and q pairs of indices. Each interval
is half open with 0 ≤ left < right ≤ n. For each minimum x in input
order, update an unsigned accumulator starting at 14695981039346656037
with `((accumulator XOR x) * 1099511628211) mod 2^64`. Print its decimal
value and a newline. This also checks the order of the answers.

The [C++](range_min.cpp) and [Rust](range_min.rs) solvers use a tree with
leaves at indices n through 2n−1 or a table with one level per power of two.
The latter looks up the longest fitting blocks at both ends of an interval.
They can overlap because their minimum is unchanged by duplicate values.
The C++ build uses GCC with `-O2 -static`. The Rust build uses `-O` with
default linkage. Each time includes input handling, including Rust's
conversion from bytes to unsigned words, and construction of the index.

## Registered inputs

The [generator](range_min.py) uses 16,381, 131,072 and 524,287 values and
250,000 queries. For each size the same array is used in all four inputs.
The short intervals have width 31. The long intervals have width
floor(n / 8) + 13. The same random draws determine the starts scaled to
the available windows. Both extreme starting positions occur even for the
largest array. Ordered queries sort the original shuffled list, preserving
duplicates and the multiset of answers.

A monotone deque computes all minima for a given width. The
[tests](test_range_min.py) compare it to direct enumeration on short
arrays containing ties, zeroes and the maximum unsigned value. They
also check the encoded queries and accumulator on sizes just below, at
and above a power of two and reproduce the registered hashes.

## Comparisons

Under the [common protocol](TRIALS.md), four builds and twelve inputs
give 48 cases, 768 native executions and 384 metered executions. There
are 24 segment / sparse pairs, 24 shuffled / ordered pairs, 24 long /
short pairs, 32 adjacent-size pairs and 24 Rust / GCC pairs. See the
[transfer report](TRIAL_REPLAY.md) for the held-out comparison.
