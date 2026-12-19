# Finding the minimum cost of merging files

A priority queue can always supply the two smallest files. Another
solution sorts all the files once and reads from two queues. Does a
single estimate capture the difference when the original files are
already sorted, or many have the same size?

## Problem

Read n from the first line and n space-separated file sizes from the
second line. All numbers are positive decimal integers. Accept up to
192,000 files, each at most 999,999 bytes. Repeatedly choose any two
files and replace them by a file of their combined size. The operation
costs one unit per byte in that new file. Print the minimum total cost
to leave one file, followed by a newline. For sizes 3, 4, 2 and 7, the
optimal merges create files of sizes 5, 9 and 16, for a cost of 30.

## Implementations

Each leaf of a merge tree contributes its size once per ancestor.
Exchanging smaller files into the deepest pair of siblings can only
reduce or preserve this cost. Contracting that pair gives the same
problem on one fewer file. Both [C++](bundles.cpp) and [Rust](bundles.rs)
therefore merge the two smallest remaining files at each step.

* **Heap** builds a binary min-heap, repeatedly removes the two smallest
  elements and inserts their sum.
* **Queues** sorts the original files, then removes each minimum from
  the front of either the remaining originals or the merged files.
  After merging sizes x ≤ y, every remaining file is at least y bytes
  long. The next sum is therefore at least 2y ≥ x + y. New files can
  go straight to the tail of the second queue.

The sum of all file sizes bounds any individual merge. Even charging
this amount for every merge fits in 64 bits. GCC uses C++20 with
`-O2 -static`. Rust uses the 2024 edition with `-O` and default linkage.
Each measurement includes parsing, allocation and output.

## Matched inputs

The [generator](bundles.py) uses 48,000, 96,000 and 192,000 files.
For each count n, it divides the interval [100,000, 868,000) into
either n equal parts (**spread**) or 16 equal parts (**tied**). It
uses each midpoint once in the spread case and n/16 times with ties.
Both versions have total size 484,000 × n and exactly six digits per
file. The largest input occupies 1,344,007 ASCII bytes.

Each multiset appears in increasing order and after a seeded shuffle.
The shuffle uses the same permutation in both domains. For any position
in the shuffled data, mapping the spread value to the midpoint of its
larger interval recovers the tied value at that position. Changing the
order preserves the optimal cost. Introducing ties can change it.

The reference sorts the remaining multiset at the start of each round.
It finds the longest even prefix whose members are at most the sum of
the two smallest sizes. Adjacent pairs in this prefix can all merge
before the next sort because none of the new files can be strictly
smaller than an element of the prefix. The [tests](test_bundles.py)
compare this calculation to exhaustive minimization over all merge
sequences for the 329 multisets of one through seven files with sizes
drawn from 1, 2, 3 and 8.

## Comparisons

The [common schedule](TRIALS.md) runs 48 build/input combinations for
768 native and 384 metered executions. Compare queues with heap in 24
pairs, shuffled with sorted in 24 pairs, tied with spread in 24 pairs
and consecutive sizes in 32 pairs. Another 24 pairs compare Rust with
GCC on the same input and method. Each build comparison includes all
differences between the programs and their libraries.
