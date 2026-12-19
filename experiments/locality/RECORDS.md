# Winning streaks from player records

Each query names a player. The player wins when their score exceeds
their mentor's score. Count the maximal streaks of wins and find the
length of the longest streak. A streak can cross a lap boundary.

The same players and mentors appear in the same proportions in two
query orders. The order changes how far consecutive lookups move and
how wins and losses are grouped. Precomputing the result for every
player trades extra work before the first query for fewer dependent
reads on each visit.

## Problem

Read four unsigned decimal integers N, L, S and P.

- The player count N is a power of two from 1 to 2,097,152.
- There are L ≥ 1 laps, with N × L ≤ 4,194,304 queries in total.
- The seed S is between 0 and 4,294,967,295 inclusive.
- P is 0 for ordered visits or 1 for shuffled visits.

Number players from 0 through N − 1. Start with x = S. For each
player i in ascending order, generate the score and mentor with two
consecutive updates. Division in the formulas takes the floor.

```text
x = (1664525 × x + 1013904223) mod 2^32
score[i] = 65536 × floor(8 × i / N) + floor(x / 65536)
x = (1664525 × x + 1013904223) mod 2^32
mentor[i] = floor(x × N / 2^32)
```

Each lap has query positions i from 0 through N − 1. For P = 0,
visit player i. For P = 1, visit the following player instead.

```text
((i XOR (i >> 7)) × 2654435761 + S) mod N
```

The right shift fills with zeros. The XOR step is invertible and
the multiplier is odd, so each lap visits every player once. A tie,
including a player paired with themselves, breaks a streak. Print
the number of streaks and the longest length, separated by one space
and followed by a newline. If no player wins, print `0 0`.

For example, `4 2 10 1` visits players 2, 3, 0, 1 twice. Each lap
gives a win, two losses and a win. The middle two wins join across
the lap boundary, so the output is `3 2`.

## Methods and verification

The [C++20](records.cpp) and [Rust 2024](records.rs) solvers build
three arrays of 32-bit words for scores, mentors and the lap order.
The `direct` builds read the player's score and mentor on each query
and use the mentor ID to read a second score. The `cached` builds
first compare each pair once, then look up a single byte per query.
Both carry the current streak length between laps.

The [oracle](records.py) uses a two-step recurrence to generate
player data. It places wins and losses into their query slots using
the modular inverse of the multiplier and the inverse XOR shift.
It counts starts and matches runs over the complete sequence.
The [tests](test_records.py) also enumerate the loss positions on
small examples, check the lap boundary and compare all four binaries
with the expected outputs. Run from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_records
```

## Comparison grid

Each [input](records-inputs.json.gz) uses seed 2,535,908,483 and
4,194,304 queries. The table gives the expected streak count and
longest length in each order.

| Players | Laps | Score and mentor arrays | Cached flags | Ordered | Shuffled |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 32,768 | 128 | 256 KiB | 32 KiB | 713216 78 | 891137 15 |
| 262,144 | 16 | 2 MiB | 256 KiB | 705520 99 | 1000000 13 |
| 2,097,152 | 2 | 16 MiB | 2 MiB | 704834 191 | 1086577 16 |

These sizes exclude the order array, which uses four bytes per
player in both methods. The measured programs include setup and
allocation. Increasing N also reduces the number of times the
cached answers are reused. A change with N can therefore reflect
both memory behavior and the cost of building the cache.

There are 12 method comparisons, 12 order comparisons and 16 steps
between adjacent sizes across the 24 cases. Each comparison changes
one axis at a time. The order comparison includes the effect of
constructing a different permutation and any effect of different
branch outcomes.

## Overlap on the registered cases

In the [Aonohako worker](TRIAL_LIMITS.md), all 24 cases finished at
2,048 ms. Use the mean of the last two runs on each CPU as that
CPU's reference. The [timing comparison](trial_worker.py) checks
each first reading against its own reference and requires both CPUs
to pass. A clear order needs the same winner by at least 1.25× on
both CPUs. For a factor of 1.30, divide the larger value by the smaller.

| First readings | Clear method orders | Method ratios within 1.30× | Times within 1.30× |
| --- | ---: | ---: | ---: |
| Native worker | 7/7 | 9/12 | 22/24 |
| Direct control | 7/7 | 7/12 | 4/24 |
| Overlap | 7/7 | 1/12 | 4/24 |

Across eight limits from 16 to 2,048 ms, the four later votes agreed
on 186 of 192 case-limit combinations. Each Overlap schedule matched
173, missing 12 timeouts and adding one. Only two limits separated
the methods. Both favored caching on shuffled GCC inputs. Overlap
predicted two passes at each limit. Its cached and direct estimates
were 10.34 and 29.25 ms at the 32 ms limit for 262,144 players,
and 35.08 and 51.76 ms at the 64 ms limit for 2,097,152 players.

The separate [direct capture](records.json.gz) shows how the error
changes with size. These are GCC `direct` times in milliseconds.
Native columns give medians of eight runs on CPU 0 / CPU 2. The
first Overlap estimates agreed across CPUs.

| Players | Native ordered | Overlap ordered | Native shuffled | Overlap shuffled |
| ---: | ---: | ---: | ---: | ---: |
| 32,768 | 6.72 / 6.70 | 25.56 | 19.68 / 18.65 | 28.94 |
| 262,144 | 23.80 / 22.55 | 26.15 | 35.93 / 36.55 | 29.25 |
| 2,097,152 | 38.80 / 40.93 | 52.07 | 96.65 / 88.70 | 51.76 |

On the largest table, shuffling more than doubled both native times.
Overlap predicted a slight speedup. A second direct capture, kept
outside the registered scores as a sensitivity check, repeated that
inversion. Ordered medians were 38.14 / 37.91 ms and shuffled medians
were 90.20 / 89.14 ms. Across all four builds, all 96 corresponding
estimates stayed within 0.2% between captures.

```sh
python3 -B -m experiments.locality.records
python3 -B -m experiments.locality.trial_worker --records
python3 -B -m experiments.locality.trial_limits --records
```
