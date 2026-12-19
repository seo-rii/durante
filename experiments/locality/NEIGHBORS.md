# Finding the next departure

A dispatcher answers requests against a fixed timetable. Each passenger
can board the first departure at or after their requested time. Count
passengers who board immediately and passengers who miss the last
departure. For everyone who boards, sum the waiting time multiplied
by the passenger's priority. Passenger priorities run from 1 to Q in
request order.

The same requests arrive in chronological order or in a permutation.
Both orders have the same counts, but they assign different weights to
the waits. This makes request order observable in the answer.

## Problem

Read four unsigned decimal integers N, Q, S and P.

- There are 1 to 524,288 departures N.
- The request count Q is a power of two from 2 to 262,144.
- The seed S ranges from 0 through 4,294,967,295.
- P is 0 for chronological requests and 1 for shuffled requests.

Each slot j from 0 through N − 1 has one departure. For passenger i
from 0 through Q − 1, use rank i if P is 0. Otherwise use the shuffled
rank below. All divisions take the floor.

```text
departure[j] = 8 × j + 2 + ((S + j × 2654435761) mod 2^32) / 2^30
shuffled_rank[i] = ((i XOR (i >> 9)) × 2246822519 + S) mod Q
arrival[i] = (8 × N × rank[i]) / (Q − 1)
```

The XOR step is its own inverse on at most 18 bits. The odd multiplier
has an inverse modulo Q. Thus each rank appears once. The number of
distinct arrival times is min(Q, 8N + 1). When Q exceeds 8N + 1, the
chronological times advance by at most one and include both endpoints.
Otherwise each step advances by at least one.

Print the exact count, missed count and weighted waiting time separated
by spaces, followed by a newline. A successful query waits at most ten
ticks since consecutive departures differ by at most eleven. The sum
fits in an unsigned 64-bit word.

For input `2 8 0 0` the departures are 2 and 12. Requests at times
0, 2, 4, 6, 9 and 11 succeed. Requests at 13 and 16 miss. The output
is `1 2 71`. Input `2 8 0 1` gives `1 2 113`.

## Comparisons

Both [C++20](neighbors.cpp) and [Rust 2024](neighbors.rs) generate
the departures and requests in arrays of unsigned 32-bit integers.

- The vector builds search the sorted departures with `std::lower_bound`
  and Rust's `partition_point` on the predicate `d < t`.
- The tree builds construct an index from the same departures. C++
  uses `std::set::lower_bound`. Rust uses the first element of a
  `BTreeSet` range starting at the requested time.

Every [registered input](neighbors-inputs.json.gz) uses 262,144 requests
and seed 2,806,093,829. The table lists the shared counts and both sums.

| Departures | Vector data | Distinct arrivals | Exact | Missed | Ordered sum | Shuffled sum |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4,096 | 16 KiB | 32,769 | 32,768 | 24 | 127801591788 | 127826275142 |
| 65,536 | 256 KiB | 262,144 | 32,766 | 2 | 128340705501 | 127830158965 |
| 524,288 | 2 MiB | 262,144 | 32,764 | 1 | 136773507910 | 127832486305 |

Vector data excludes the 1 MiB of requests, allocator overhead and
any extra index. Tree shape, key packing and allocation depend on
the language library. Each complete process includes building the
timetable, index construction where used, query generation, all
searches and cleanup. A change in size also changes the spacing of
arrivals and the cost of building larger structures. A change in
order can affect branch prediction as well as the reuse of cached
data. These comparisons cannot isolate a cache penalty by themselves.

The 24 cases give 12 method comparisons within one language, 12 order
comparisons and 16 adjacent size comparisons. The [shared schedule](walk_measure.py)
balances the four builds on each input and reverses the order on the
second CPU.

## Independent checks

The [oracle](neighbors.py) enumerates requests chronologically,
undoes the permutation to recover priorities and checks just the
arrival slot and its successor. The [tests](test_neighbors.py)
scan small timetables directly in passenger order, exercise exact and
late arrivals, verify the registration and comparison grid, and run
all four executables. From the Durante root, run

```sh
python3 -B -m unittest experiments.locality.test_neighbors
```

## Depth on the registered timetables

The [direct capture](neighbors.json.gz) covers 576 launches. The
[child timer](TRIAL_CLOCK.md) measured eight native runs and two
runs per client for each case on each CPU. The table shows native
medians of eight and first Depth estimates in milliseconds for
CPU 0 / CPU 2.

| Departures | Method | Native ordered | Native shuffled | Depth ordered | Depth shuffled |
| ---: | --- | ---: | ---: | ---: | ---: |
| 65,536 | GCC vector | 9.30 / 8.95 | 28.91 / 28.94 | 8.45 / 8.45 | 26.66 / 26.66 |
| 65,536 | GCC tree | 13.64 / 13.91 | 34.51 / 34.09 | 22.06 / 22.06 | 23.65 / 23.65 |
| 524,288 | GCC vector | 16.01 / 15.85 | 46.66 / 46.86 | 20.45 / 20.45 | 44.17 / 44.17 |
| 524,288 | GCC tree | 65.75 / 61.88 | 190.41 / 185.72 | 57.93 / 57.94 | 61.78 / 61.71 |
| 524,288 | Rust vector | 13.15 / 13.88 | 33.68 / 28.21 | 11.32 / 11.32 | 23.62 / 23.62 |
| 524,288 | Rust tree | 25.11 / 24.00 | 47.66 / 45.34 | 27.41 / 27.52 | 28.24 / 28.24 |

In ten of the twelve method comparisons, the slowest run of one
method beat the fastest run of the other method on each CPU.
Depth picked the winner in all ten. Comparing native medians across
all twelve pairs showed one reversal. With 65,536 departures and
shuffled requests, Depth favored the GCC tree. The GCC vector won
natively by less than 1.20× on each CPU.

Depth detected a slowdown from shuffling in all twelve comparisons.
The largest GCC tree slowed down by 2.90× / 3.00× natively and
1.07× / 1.06× in Depth. The largest Rust tree also showed little
change in Depth. Across all sizes, 3 of 12 tree-to-vector ratios,
5 of 12 shuffled-to-ordered ratios and 15 of 24 individual times
were within a factor of 1.30 on both CPUs.

Replay the fixed measurements from the Durante root.

```sh
python3 -B -m experiments.locality.neighbors
```

## Rechecking the selected child

[Resident](RESIDENT.md) follows a selected child pointer through a
register copy. On 524,288 shuffled records the first GCC tree estimate
on CPU 0 rose from 61.78 to 155.01 ms. The original CPU medians were
about 190 and 186 ms. The smaller shuffled trees gave 14.24 and
30.54 ms. These observations informed the new sampler.
