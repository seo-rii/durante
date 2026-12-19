# Counting visitors over multiple days

Clearing a dense array and advancing a generation counter are two
common ways to reset a visited set. Both solvers start with the same
zeroed table and touch the same entries on the first day. As the
table grows, do the measurements distinguish sparse updates from
repeated full resets?

## Problem

Read four unsigned decimal integers N, D, V and S. The visitor ID
range N is a power of two between 1 and 4,194,304. The number of days
D is between 1 and 64, visits per day V between 1 and 8,192 and
initial state S between 1 and 4,294,967,295. Bounds are inclusive.

Generate D consecutive groups of V visits from one xorshift32 stream,
starting with x = S. On each visit update x using the following
operations in order, discarding bits outside the unsigned 32-bit word.

```text
x = x XOR (x << 13)
x = x XOR (x >> 17)
x = x XOR (x << 5)
```

The visitor ID is x modulo N after the update. Day d contributes d
times the number of distinct visitors on that day, counting days from
1. A visitor can contribute again on a later day. Print the total
score followed by a newline.

For input `8 2 3 1` the IDs are 1, 1, 5 on day 1 and 7, 1, 0 on day 2.
The score is 1 × 2 + 2 × 3 = 8.

## Solvers and oracle

The [C++20](epochs.cpp) and [Rust 2024](epochs.rs) solvers allocate
N zeroed 32-bit words. On each visit they test whether the stored
word differs from the current mark, then write that mark. The
`clear` builds always use mark 1 and zero the table between days.
The `stamp` builds use the day number as the mark. No day number can
wrap and the score is bounded by 8,192 × 64 × 65 / 2 = 17,039,360.

The [oracle](epochs.py) splits the [stream](visitset.py) into groups
and constructs a fresh Python set for each group. The [tests](test_epochs.py)
also check first occurrences by searching previous visits within each
day, reject malformed inputs and compare exact answers for all builds.
Run from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_epochs
```

## Registered comparisons

Each [input](epochs-inputs.json.gz) uses 48 days, 5,461 visits per day
and seed 3,932,782,937. That holds the stream of 262,128 states fixed.
The clear volumes below count 47 resets, excluding initial allocation.

| N | Table size | Bytes cleared between days | Score |
| ---: | ---: | ---: | ---: |
| 4,096 | 16 KiB | 770,048 | 3,551,829 |
| 16,384 | 64 KiB | 3,080,192 | 5,465,865 |
| 131,072 | 512 KiB | 24,641,536 | 6,287,296 |
| 1,048,576 | 4 MiB | 197,132,288 | 6,404,385 |
| 4,194,304 | 16 MiB | 788,529,152 | 6,417,519 |

At the largest size a day can touch at most 5,461 of 4,194,304 entries.
The total bytes cleared describe the source loops. Compiler and library
choices, allocation and cache behavior can all affect the cost of these
writes and the random visits that follow.

Five sizes and four builds give 20 cases. There are 10 method
comparisons at fixed compiler and N and 16 comparisons of adjacent
sizes at fixed build. The [isolated timer](TRIAL_CLOCK.md) includes
allocation, generation, resets, visits, output and cleanup.
