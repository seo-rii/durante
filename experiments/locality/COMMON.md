# Longest common subsequence of two words

Read two whitespace-separated words of 1 to 10,000 uppercase ASCII
letters each. Print the maximum length of a sequence obtainable from
both by deleting letters without changing their order, followed by a
newline. For example, `ABCBDAB` and `BDCABA` share the four-letter
subsequence `BCBA`.

## Two algorithms

The [C++](common.cpp) and [Rust](common.rs) programs keep the second
word on the horizontal axis. Let n and m be the first and second
word lengths respectively.

* **Row** updates one length for every prefix of the second word.
  Equal letters extend the previous diagonal value by one. Different
  letters keep the larger value from above or the left. This takes
  n × m cell updates with m stored lengths.
* **Bits** stores a set bit at each column where the length increases
  by one. Prepare a mask for the positions of each possible letter
  in the second word. Start the row S at zero. For each letter of the
  first word, form X = S OR mask and Y = (S << 1) OR 1. The new row
  is X AND NOT (X − Y). Count the set bits of the last row.

Each set bit of the old row marks the earliest endpoint of a common
subsequence of its length. The shifted bits and the initial 1 start
intervals immediately after those endpoints and at the first column.
Within each interval X marks both the old endpoint, if present, and
possible earlier endpoints from the new letter. Subtraction clears
the first set bit of X in that interval. Intersecting the complement
with X selects just that endpoint. Only the last interval can lack an
endpoint. An outgoing borrow there has no effect. The implementations
carry both the shift and the subtraction across 64-bit words. Padding
can never add a match because X has zeros in the padding.

## Inputs and checks

The [generator](common.py) starts the two words from seeds `0x853C49E6`
and `0x97D223C1`. For each letter, advance the state to
(1,664,525 × state + 1,013,904,223) modulo 2³². Take letter number
⌊26 × state / 2³²⌋ with A numbered zero. Write each word on its own
line. Longer inputs extend the same prefixes. Each program reads
the words directly.

| Characters per word | Row cell updates | 64-bit updates | Answer |
| ---: | ---: | ---: | ---: |
| 1,024 | 1,048,576 | 16,384 | 326 |
| 4,096 | 16,777,216 | 262,144 | 1,332 |
| 8,193 | 67,125,249 | 1,056,897 | 2,657 |

The counts omit mask preparation and final population counts. The
last input leaves exactly one valid bit in the last word.

The independent Python oracle lists all positions of each letter
in the second word in descending order. Scan the first word and
append the corresponding lists conceptually. A strictly increasing
subsequence of positions uses at most one position for each letter
of the first word. Its length is attainable in both words, and every
common subsequence gives such a sequence of positions. The oracle
maintains the smallest ending position for each attainable length.

[Tests](test_common.py) compare the oracle with explicit subsequence
sets on all 961 pairs of binary words of lengths zero through four.
All four builds check unequal lengths, repeated letters, 64-bit
boundaries, a borrow spanning several words and malformed inputs.

## Builds and comparisons

GCC uses `g++ -std=c++20 -O2 -static -Wall -Wextra -Werror` with
`-DBITS` for the packed method. Rust uses
`rustc --edition 2024 -O -Dwarnings` with its default linking options
and `--cfg bits` for the packed method.

The [schedule](walk_measure.py) has 12 executable and input pairs
across two CPUs. Each pair gets eight native runs per CPU and two
runs per client per CPU. Compare bits to row for six pairs, consecutive
sizes within each build for eight pairs and Rust to GCC for six pairs.

## A dependency in the rolling row

For length 8,193 the native GCC medians were 165.67 and 168.62 ms.
Rust took 118.70 and 120.18 ms. [Resident](RESIDENT.md) put GCC
first at 60.34 ms against 86.77 ms. The GCC loop frequently uses the
preceding cell to conditionally select the next maximum, in a path
broken up by a match branch. [Recurrence](RECURRENCE.md) follows
the result through the write and the next comparison. It estimates
123.00 ms for GCC and 86.79 ms for Rust on the first schedule. This
restores the ordering, while both times remain low.

The pattern requires an observed return through a particular sequence
of operations. In an exploratory input with every symbol equal the
branch takes a different path. The order still reversed in that run.
This input informed diagnosis and is outside the registered totals.
