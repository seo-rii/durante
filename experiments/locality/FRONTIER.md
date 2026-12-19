# Shortest paths with free roads and toll roads

Changing only vertex numbers preserves distances, traversal order and
the number of queue operations in each algorithm. It changes where
the program reads the adjacency list and distance table. Can one
measurement predict that effect and the choice of algorithm?

## Problem

A directed graph has n vertices numbered 0 through n − 1. Each vertex
has d outgoing roads in a specified order. Every road costs either
zero or one. For each of q depots find the minimum toll paid to reach
each vertex, including the depot itself. Sum all nq distances and
print the unsigned total in decimal followed by a newline.

Use little-endian unsigned 32-bit words. Supply n, d, q, the q depots
and n rows of d words. Each word in a row is twice the destination
number plus the toll. Require 1 ≤ n ≤ 196,608, 1 ≤ d ≤ 10 and
1 ≤ q ≤ 3. All vertices must be reachable from every depot.

## Methods

Compile [frontier.cpp](frontier.cpp) with GCC and Clang at
`-O2 -static`. Both programs store the graph in input order. They
run a separate search for each depot, enqueue only strict distance
improvements and skip outdated entries.

* **Deque** uses 0–1 BFS. A free road adds a vertex at the front,
  and a toll road adds it at the back.
* **Heap** uses Dijkstra's algorithm with a binary min-heap. Its
  comparator sees only cost. Breaking ties by vertex number would
  change the order of equal-cost operations after renumbering.

The [generator](frontier.py) finds the expected total by closing
each cost layer under free roads before moving to the next layer.
The [tests](test_frontier.py) decode small cases, compare all depot
totals with Floyd–Warshall and check that transforming a row preserves
neighbor order. Registration executes both programs with both compilers
on all full inputs and checks their answers.

## Controls

Use n = 4,096, 32,768 and 196,608, each with d = 4 and 10. Set the
three depots at 0, floor(n/3) and floor(2n/3) before any permutation.
The largest input uses 7,864,344 bytes.

* **Local** starts with a directed ring. For each vertex draw nine
  more offsets uniformly without replacement from −512 through 512,
  excluding 0 and 1. Wrap around the ring. Each of the ten roads
  gets an independent three-bit ticket. Only ticket zero grants free
  travel. Use the first d roads of every row so that increasing d
  retains the previous graph. Seed the generator with 0x42b5d3a7 XOR n.
* **Permuted** uses one shuffled list of vertex numbers per size,
  seeded with the local seed XOR 0xffffffff. Apply this permutation
  to depots, source rows and destination numbers. Preserve every
  toll, adjacency order and shortest path. This measures the cost of
  the new memory layout on the same graph.
* **Cheap** keeps local numbering and makes tickets 0 through 3
  free, raising the probability from one eighth to one half. The
  lower tolls can change search order, queue size and the answer.
  This comparison and the change of degree each allow the amount of
  algorithmic work to vary.

## Measurement

Follow the [four-build protocol](TRIALS.md) with fixed v15 prices.
Eighteen inputs and four executables give 72 combinations, 1,152
native launches and 576 metered launches. Score 36 method ratios
(heap / deque), 24 layout ratios (permuted / local), 24 toll ratios
(cheap / local) and 36 degree ratios (10 / 4). Report choices by
compiler and the effect of renumbering by build. Use the later seven
native readings on each core as a separate reference for the first
CPU reading and first meter reading when choosing a method.

Run `python3 -B -m experiments.locality.frontier` from the repository
root to replay the frozen measurements. Append `--register` and a
fresh path to recreate the input registration. Run
`python3 -B -m unittest experiments.locality.test_frontier experiments.locality.test_walk_measure`
to check the generator, reference and shared schedule.

## Frozen outcome

The [1,728 launches](frontier.json.gz) used the [four-build schedule](TRIALS.md).
The candidate was fixed as `ADAPTIVE` before timing. A change in score
shows the control followed by the candidate.

| Comparison | Ratio within factor 1.30 | Stable order | At least 2× | Kept below 2× |
| --- | ---: | ---: | ---: | ---: |
| Heap / deque | 32/36 | 23/23 | 9/9 | 22/24 |
| Permuted / local | 21/24 | 0/0 | 0/0 | 24/24 |
| More zero edges / local | 20/24 | 5/5 | 0/0 | 24/24 |
| Ten / four outgoing edges | 25/36 | 11/11 | 0/3 | 30/30 |

For absolute times the control was within a factor of 1.30 on
9/72 cases and the candidate on 9/72. The largest
candidate change between repeat estimates was 0.968%. Child CPU
time for 288 metered launches per arm was 23.912 s and 24.385 s.

The later seven native readings agreed on 36/36 method orders.
First CPU measurements got 35/36, the control 36/36 and the candidate 36/36.
The respective method ratio counts within 1.30 were 29, 30
and 30 out of 36.

Every one of the 23 stable method choices and all nine large
method slowdowns transferred with either client. Both clients
also missed all three agreed twofold slowdowns from the increase
in degree. There were no stable layout orders across the two
cores. The 21/24 layout result concerns the size of the ratio.
