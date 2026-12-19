# Counting reachable pairs in a directed acyclic graph

Does a single estimate follow the change in search cost when the same
number of edges forms short or long paths? Two further inputs describe
isomorphic graphs with different vertex numbering. They give a check on
the effect of spacing while holding the amount of traversal fixed.

## Problem and solvers

Read n and m in ASCII decimal, followed by m pairs u, v with
0 ≤ u < v < n. Each pair gives an edge from u to v. Leading zeros are
allowed. The bounds are 1 through 8,192 vertices and 0 through 65,536
edges. Print the number of distinct ordered pairs of vertices joined by
a directed path of at least one edge, followed by LF. Multiple paths
between a pair contribute one to the count.

The [C++](closure.cpp) and [Rust](closure.rs) implementations store
outgoing neighbors in input order. Each has two builds.

* Search starts a depth-first traversal at every vertex. Each newly
  discovered vertex gets the current start number as a visitation stamp.
  The next search reuses the stack and the same array of stamps.
* Bits visits vertices in reverse numerical order. The row for vertex u
  includes the bit for every successor v and all the bits already set
  in v's row. The sum of population counts gives the answer. Even a sink
  has a full row of 64-bit words.

The GCC build uses C++20, `-O2` and static linkage. Rust uses the 2024
edition, `-O` and default linkage. Input parsing, startup, allocation
and cleanup all contribute to each timing.

## Registered inputs

The [generator](closure.py) uses n = 1,536, 3,072 and 6,144. Put h = n/2.
Each vertex from 0 to h−1 has two outgoing edges and its own sink in
the upper half. A seeded permutation assigns sinks once per size. Each
vertex's second edge always goes to its own sink. Endpoint fields have
four decimal digits, so the four layouts have identical byte lengths.

| Layout | Destination of the first edge |
| --- | --- |
| Flat | Sink of the next vertex, wrapping at h |
| Blocks | Next vertex in a chain of 64 consecutive vertices |
| Striped | Next vertex in a chain of 64 spaced h/64 apart |
| Chain | Next vertex in a single chain of length h |

The last vertex of each chain points to the sink of its first vertex.
A chain of length L contributes L(L+1)−1 reachable pairs. A start with
k vertices left, including itself, reaches k−1 later vertices and k
corresponding sinks, plus the first sink unless already included.
Search traverses L(L+1) edges over these starts. Flat has exactly n
reachable pairs and n edge visits.

| Layout at n = 6,144 | Reachable pairs | Edges visited by search |
| --- | ---: | ---: |
| Flat | 6,144 | 6,144 |
| Blocks or striped | 199,632 | 199,680 |
| Chain | 9,440,255 | 9,440,256 |

Bits performs 589,824 word unions and the same number of word population
counts on each of these four largest inputs. Its matrix occupies 4.5 MiB.

The [tests](test_closure.py) propagate origins forward along the actual
encoded edges to check the answers and visit counts. They verify that
oracle by enumerating paths on all 1,099 graphs of up to five vertices
in topological order. They also check the exact renumbering from blocks
to striped and compare the regenerated input and answer hashes.

## Comparisons

The [common protocol](TRIALS.md) gives 48 cases, 768 native executions
and 384 metered executions. There are 24 bits versus search comparisons
and 32 adjacent-size comparisons. The 36 layout comparisons cover chain
versus flat, chain versus blocks and striped versus blocks. The 24 Rust
versus GCC comparisons keep the same method and input.
