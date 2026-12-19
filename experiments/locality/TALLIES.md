# Daily reports on cumulative events

A venue records arrivals at numbered gates. A report at gate x asks
how many arrivals have occurred so far at gates 0 through x, inclusive.
The daily program repeats. Counts carry over from one day to the next.
How well does the meter predict the relative cost of two online
solutions when the share of reports rises from 1 in 64 to 3 in 4?

## Problem

Read five unsigned decimal integers N, P, D, S and M.

- N is the number of gates. It is a power of two from 1 to 262,144.
- P is the number of operations per day. D is the number of days.
  Both are between 1 and 65,536 and P × D is at most 1,048,576.
- S is a seed between 0 and 4,294,967,295.
- M selects the mix of updates and reports.

Initialize all counts to zero once. At the start of each day, reset
the generator state to S. For each operation j from 1 to P, select
the gate with the following rule.

```text
state = (1664525 × state + 1013904223) mod 2^32
x = floor(state / 16384) mod N
```

For M = 0, request a report every 64th operation and record one
arrival at each other operation. For M = 1, record one arrival when
j mod 4 equals 1 and request a report at each other operation.

For every report, add its answer to a total. Also accumulate the answer
multiplied by the global operation number, starting at 1 and continuing
across days. Print the total followed by the weighted total, separated
by one space and terminated by a newline. Each prefix count fits in
32 bits. The weighted sum is at most (P × D)³, which fits in 64 bits.

For example, `1 4 3 0 1` records one arrival at the only gate at
the start of each day. The next three reports return 1 on day one,
2 on day two and 3 on day three. The output is `18 150`.

## Solvers and oracle

Both [C++20](tallies.cpp) and [Rust 2024](tallies.rs) process every
operation in order with 32-bit counters and 64-bit output sums.

- The Fenwick tree has N + 1 counters. Updates and prefix queries each
  visit at most 1 + log₂ N entries.
- The blocked solution has one counter per gate and one per group of
  256 gates. An update increments two counters. A query sums every
  complete group before the queried gate's group and reads the
  individual counts in that group through the requested gate.

The [oracle](tallies.py) keeps a sorted list of the first day's
arrivals. At a report in position j it computes the rank a of the
gate among arrivals so far, counting ties. After the day ends it finds
the corresponding rank b among all the day's arrivals. On day d,
counting from zero, the answer is a + db and its weight is j + dP.
The oracle sums the linear and quadratic terms using the sums of
integers and squares. The [tests](test_tallies.py) also scan every
earlier arrival for small schedules, including queries at both
sides of a block boundary.

## Trial design

The [six inputs](tallies-inputs.json.gz) use 32,768 operations per
day, 16 days and seed 2,241,787,716. Every run processes 524,288
operations. Each mix runs at N = 256, 8,192 and 262,144.

| Mix | Arrivals | Reports |
| --- | ---: | ---: |
| Updates | 516,096 | 8,192 |
| Queries | 131,072 | 393,216 |

The counter array for individual gates occupies 1 KiB, 32 KiB or
1 MiB. Increasing N also changes the number of entries visited per
query and the frequency of ties. Repeating the same day reuses the
same gate sequence. A single run includes initialization, generation,
all updates and reports, output and process cleanup.

The four builds produce 24 cases. Compare the two methods within
each compiler and input in 12 pairs. With the build fixed, compare
the mixes in 12 pairs and successive domain sizes in 16 pairs.
The [shared schedule](walk_measure.py) interleaves builds and
reverses the acquisition order on the second CPU.

```sh
python3 -B -m unittest experiments.locality.test_tallies
python3 -B -m experiments.locality.tallies
```

## First observations

[Cursors](CURSORS.md) tracked the change of winner when queries
became frequent at all three sizes under both compilers. For GCC
with the largest domain, updating often favored blocked counts
at 5.80 and 5.71 ms against 11.68 and 11.87 ms on the two CPUs.
Cursors estimated 4.83 and 15.24 ms respectively on CPU 0.
For frequent queries the Fenwick tree took 9.77 and 9.91 ms while
the blocked version took 162.97 and 164.96 ms. Cursors estimated
12.01 and 89.40 ms. It picked the winner but substantially
underestimated the slowdown.
