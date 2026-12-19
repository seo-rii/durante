# Minimum spanning trees on rings with chords

Read three unsigned decimal integers N, K and S. N is a power of two
from 4 to 32,768. K ranges from 1 to min(24, N/4). S is a 32-bit seed.
For every vertex u from 0 through N − 1 and every j from 0 through
K − 1, insert an undirected edge between u and v with weight w.
Use unsigned 32-bit arithmetic, including wraparound on multiplication.

```text
step = 1 + ((j × 0x9e3779b9) mod (N/4))
v = (u + step) mod N
x = (S XOR (32 × u + j)) × 0x7feb352d
x = (x XOR (x >> 16)) × 0x846ca68b
w = x XOR (x >> 15)
```

The first step closes a ring, ensuring connectivity. The odd multiplier
gives K different steps, each at most N/4. Reverse directions cannot
duplicate an edge. The weight function permutes 32-bit values, so all
N × K edges have different weights. Print the total weight of a minimum
spanning tree and the largest edge weight in it, separated by a space
and followed by a newline. For example, `8 2 3` yields `8070752191 2420394188`.
The total fits in an unsigned 64-bit integer.

The [C++20](junctions.cpp) and [Rust 2024](junctions.rs) builds use two
algorithms. Kruskal sorts the edges and joins components by size with
path halving. Prim builds an adjacency list, tracks the cheapest edge
to each unvisited vertex and skips stale heap entries. Both stop once
all vertices belong to the tree. The [Python oracle](junctions.py) uses
Borůvka's algorithm. In each round it selects the cheapest edge leaving
each component, removes duplicate selections and contracts the resulting
forest by a flood fill. The [tests](test_junctions.py) also enumerate all
spanning trees for tiny inputs and check graph structure, compiler
agreement, invalid requests and the registration.

## Fixed inputs

Set S to 1,420,246,045. The dense case retains every sparse edge with
its original weight. The two graphs have degrees 4 and 48 respectively.
The table shows total and peak weights.

| Vertices | Sparse, K = 2 | Dense, K = 24 |
| ---: | --- | --- |
| 2,048 | `2340479484658 3901616956` | `216771678048 636543372` |
| 8,192 | `9355290690899 3915918384` | `860651562081 838638682` |
| 32,768 | `37584045539421 4009184431` | `3477205591791 892990163` |

Four builds and six inputs yield 12 method comparisons, 12 density
comparisons and 16 adjacent size comparisons. The [schedule](walk_measure.py)
runs each build and input eight times natively and twice per client on
each CPU. Each run includes graph generation, solving and output.
