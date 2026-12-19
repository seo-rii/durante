# Who owns each ticket?

Owners 1 through N receive consecutive ranges of ticket numbers,
starting at zero. A range may be empty. For Q ticket queries report
the sum of the one-based owner numbers and their sum weighted by the
one-based query position. Separate the two unsigned decimal results
with one space and print a final newline.

## Reconstructing the input

Read four unsigned decimal integers N, Q, O and S. N and Q are powers
of two, with 2 ≤ N ≤ 2²⁰ and 64 ≤ Q ≤ 2¹⁸. O is 0 or 1 and
0 ≤ S < 2³². All shifts below are logical. Use 32-bit unsigned
arithmetic in the mixing function, with products reduced modulo 2³².

```text
mix(x)
    x = (x xor (x >> 16)) × 0x7feb352d
    x = (x xor (x >> 15)) × 0x846ca68b
    return x xor (x >> 16)
```

For pair p, starting at p = 0, allocate
8,192 × (mix(S xor (2³¹ + p)) mod 9) tickets to owner 2p + 1.
Give the remainder of the pair's 65,536 tickets to owner 2p + 2.

Divide all tickets into 64 equal consecutive segments of length
L = 512N. For each zero-based position i let j = i when O = 0,
or j = (i × 0x9e3779b9) mod Q when O = 1. Query ticket

```text
floor(64j / Q) × L + (mix(S xor j) mod L).
```

The odd multiplier permutes the positions. Both orders request the
same multiset. Order 0 groups requests from each segment together.
Order 1 disperses requests across segments. The unweighted sum stays
the same, while the weighted sum checks each sequence separately.
For example, `2 64 0 0` gives `64 2080`. The first owner has every
ticket in this pair.

## Algorithms and oracle

The [C++](tickets.cpp) and [Rust](tickets.rs) implementations build
an array of exclusive range ends of length N. Ticket t belongs to
the first owner with an end strictly greater than t. The strict
comparison skips empty owners and assigns boundary tickets correctly.

* **Search** uses a binary search per query in its original position.
  Total time is O(N + Q log N) with O(N) storage.
* **Sweep** sorts pairs of ticket number and original position,
  advancing a single owner cursor. It uses the original position to
  accumulate the weighted sum. Total time is O(N + Q log Q) with
  O(N + Q) storage.

The [oracle](tickets.py) uses the fixed total per pair. Division by
65,536 selects the pair and the ticket's offset resolves its owner.
The inverse permutation gives each ticket's dispersed position during
the same pass. [Small tests](test_tickets.py) explicitly allocate
lots of 8,192 tickets and check the first and last ticket in every
lot. All answers fit in 64 bits since the larger sum is at most
N × Q × (Q + 1) / 2.

## Registered cases

Hold Q = 262,144 and S = 1,640,531,527 fixed. Each owner end occupies
eight bytes. With 131,072 owners the final exclusive end is exactly
2³². The largest case has 2³⁵ tickets.

| Owners | Ends | Sum | Weighted, clustered | Weighted, dispersed |
| ---: | ---: | ---: | ---: | ---: |
| 4,096 | 32 KiB | 537013974 | 93839501401739 | 70387996418739 |
| 131,072 | 1 MiB | 17180126730 | 3002257383992241 | 2251870476243049 |
| 1,048,576 | 8 MiB | 137437944874 | 24017488172025700 | 18014339224540724 |

Four builds and six inputs give 12 method pairs, 12 order pairs
and 16 adjacent size pairs. The [schedule](walk_measure.py) assigns
eight native runs and two per client on each of two CPUs for every
build and input. Changing N varies the cost of building the array
as well as its size. Query generation and checksums are included.

```sh
python3 -B -m unittest experiments.locality.test_tickets
python3 -B -m experiments.locality.tickets
```

## Measured response to query order

At 1,048,576 owners the Rust search had native medians of 26.93
and 26.31 ms for clustered queries and 73.53 and 66.37 ms for
dispersed ones. [Layout](LAYOUT.md) estimated 19.07 and 19.06 ms
in the first schedule. In this executable a conditional move
can replace the index used by the immediately preceding memory
comparison. The prior value was no longer visible at the loop
boundary. GCC used a different loop. Its estimates were 34.58
and 92.19 ms against native medians of 31.27 and 31.78 ms for
clustered queries and 62.94 and 63.19 ms for dispersed ones.

On the [worker](TRIAL_LIMITS.md), Layout matched six of ten clear
method orders on both CPUs, and one of 12 speed ratios was within
1.30× on both. The paired control matched seven orders and three
ratios. These results include the work of building the table.

[Address](ADDRESS.md) recovered the change for Rust at 1,048,576
entries. The first estimates rose from 17.69 to 98.08 ms as queries
spread out. The factor of 5.54 overshoots both native ratios (2.73
and 2.52). At 4,096 entries both estimates remained near 5.5 ms.
The GCC estimates above survived the change. These are repeat
measurements on development inputs.
