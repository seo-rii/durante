# Online ancestor queries

A resolver answers a sequence of requests on a rooted tree. Each
request gives a starting node and a number of generations to go back.
The next request depends on the previous answer, so the resolver must
answer in order. When is it worth building a table of long jumps?

## Problem

Read five unsigned decimal integers N, Q, K, S and P.

- N is the number of nodes, a power of two from 1 to 262,144.
- Q is the number of queries, from 1 to 65,536.
- K is the maximum distance, a power of two from 1 to 256.
- S is the seed, from 0 to 4,294,967,295.
- P selects ordered storage (0) or shuffled storage (1).

Nodes have logical labels 0 through N − 1. Label 0 denotes the root
and its own parent. Divide labels into consecutive groups of 512.
The first node of every group has parent 0. Every other node has
the preceding label as its parent. A query for k generations above
a node follows exactly k parent edges, staying at the root once it
reaches it.

Initially set x to S and answer to 0. For each i from 0 through Q − 1,
generate the query as follows. All right shifts fill with zeros.

```text
x = (1103515245 × x + 12345) mod 2^32
node = ((x >> 14) XOR answer) mod N
code = (40503 × i + S) mod 65536
k = 1 + ((code XOR (code >> 7)) mod K)
answer = logical label of the k-th ancestor of node
```

Print the number of answers equal to 0 and the sum of (i + 1) × answer,
separated by a space and followed by a newline. The sum is less than
2^50 even at the largest N and Q.

For example, `1024 7 8 42 1` first requests three generations above
548 and receives 545. The next query requests six above 4, reaching
the root. The seven answers are 545, 0, 658, 834, 958, 676 and 777.
The output is `1 20140`.

## Storage and algorithms

Ordered storage maps each logical label j to slot j. Shuffled storage
uses the following permutation.

```text
u = (2654435761 × j + S) mod N
slot(j) = ((u XOR (u >> 9)) × 2246822507) mod N
```

The multipliers are odd and N is a power of two. The XOR shift is
invertible from high to low bits. Both layouts therefore cover every
slot exactly once, and changing the layout preserves the requests
and answers. A separate array maps slots back to logical labels.

The [C++20](ancestors.cpp) and [Rust 2024](ancestors.rs) programs
each have two builds. The walk stores one parent slot per node and
follows the links in sequence. Binary lifting builds one level per
bit in K. Each new level applies the preceding one twice. A query
follows one jump for each set bit of k. The jump table has at most
nine levels of 32-bit slots and takes at most 9 MiB. Each algorithm
also uses at most 1 MiB for the logical labels.

## Fixed inputs and checks

The [study](ancestors.py) fixes N at 262,144, Q at 65,536 and S at
3,141,592,653. It crosses three maximum distances with both layouts.
Multiplication by 40,503 followed by addition and the XOR shift
permutes all 16-bit codes over this query count. Each distance from
1 to K occurs exactly Q / K times. The table counts parent and jump
lookups in the query loop. The measurements also include table
construction, query generation, answer conversion and output.

| K | Walk lookups | Jump levels | Jump lookups | Expected output |
| ---: | ---: | ---: | ---: | --- |
| 1 | 65,536 | 1 | 65,536 | `108 281358658190124` |
| 32 | 1,081,344 | 6 | 165,888 | `2173 271494369910532` |
| 256 | 8,421,376 | 9 | 262,400 | `16411 209593649093285` |

The independent oracle subtracts k from the logical node when
k ≤ node mod 512 and returns 0 otherwise. [Tests](test_ancestors.py)
check this formula by constructing parents and walking small trees,
test both layouts in all four builds, reject invalid input and check
the query frequency and registration.

The 24 executable and input pairs give 12 method comparisons, 12
layout comparisons and 16 comparisons between consecutive choices of K.
Each CPU uses the same [four-build schedule](walk_measure.py), with
eight native launches and two per client for each pair. Worker checks
use the common eight limits from 16 to 2,048 ms.

## First acquisition

The [Resident client](RESIDENT.md) selected the right method in
all six cases where the native speed difference was at least 25%
on both worker CPUs. It missed two of 186 stable deadline verdicts
and matched three of four cases with exactly one passing method.
Seven of 12 worker ratios and three of 24 worker times agreed within
a factor of 1.30 on both CPUs.

For the Rust parent walk at K = 256 on shuffled storage, both
native medians (97.34 and 116.65 ms) substantially exceeded the
control estimate (9.30 ms). The candidate estimated 91.20 ms.
On the same input it priced the lifted version at 9.59 ms against
native medians of 17.05 and 18.88 ms. This leaves the winner intact
while exaggerating the speedup.
