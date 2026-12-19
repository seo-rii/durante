# When does it pay to sort?

A scan avoids preprocessing and reads every element for each query.
Sorting pays an initial cost and answers later queries by binary search.
Can a fixed meter identify a change in the faster method when only the
number of queries changes?

## Problem

Read three unsigned decimal integers N, Q and S with
1 ≤ N ≤ 524,288, 1 ≤ Q ≤ 512 and 0 ≤ S < 2³².
A draw updates its state to (1,664,525 × state + 1,013,904,223)
modulo 2³², then returns the upper 16 bits of that state.

Generate N array values from a state initialized to S. Generate Q
thresholds from a second state initialized to 2³² − 1 − S. For each
threshold T in order, print the number of array elements less than or
equal to T, followed by a newline. Count duplicate values separately.

For example, input `3 4 8349` gives

```text
0
3
2
3
```

## Programs and answers

Both [C++20](thresholds.cpp) and [Rust 2024](thresholds.rs) store
32-bit unsigned values. The `scan` method counts each successful
comparison in one linear pass per query. The `sorted` method sorts
the array once, then locates the end of the prefix ≤ T with
`std::upper_bound` or `partition_point`. Each run includes array
generation, all preprocessing and output. The [builds](thresholds.py)
use static GCC at `-O2` and Rust at `-O`. The second method adds
`-DSORTED` or `--cfg sorted`.

The [oracle](thresholds.py) builds a frequency table with 65,536
entries and takes its inclusive prefix sums. Each query then needs
one table lookup. The study verifies every output line. Even 512
six-digit counts and their newlines fit in 3,584 bytes.

## Registered comparisons

The ten inputs combine N of 131,072 or 524,288 with Q of 2, 16, 64,
192 or 512. All use S = 1,590,766,135. The smaller array is a prefix
of the larger one. The query sequence is identical for both arrays.
Increasing Q extends that sequence while preserving all earlier
queries and answers at the same N.

* The 20 method pairs hold compiler, N and Q fixed. The four series
  defined by compiler and N let us look for a switch in the winner.
* The 32 adjacent query-count pairs hold build and N fixed.
* The 20 size pairs hold build and Q fixed.

The [tests](test_thresholds.py) verify the full input registration,
prefixes, paired comparisons, execution order and small examples on
all four builds. They cover equality and thresholds of 0 and 65,535.
Run them from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_thresholds
```

## Observed change of method

With [Feedback](FEEDBACK.md) fixed in advance, all four compiler
and array size combinations preferred the scan through Q = 64 and
sorting from Q = 192. The first estimates on both cores agreed with
all 20 orders from the later direct readings. Of these, 17 reached a
factor of 1.25 on both cores. At N = 524,288 the GCC example shows
why order alone does not establish the size of the gain.

| Q | Method | Direct medians, ms | First estimate on CPU 0, ms | Later worker times, ms |
| ---: | --- | ---: | ---: | ---: |
| 64 | Scan | 16.00 · 16.57 | 16.01 | 15.82 · 19.26 |
| 64 | Sort | 34.60 · 34.42 | 23.97 | 35.46 · 36.10 |
| 192 | Scan | 39.31 · 37.87 | 39.83 | 52.44 · 49.48 |
| 192 | Sort | 35.84 · 34.22 | 24.09 | 35.74 · 37.72 |

The worker ran 1,920 native requests on the 16–2,048 ms grid.
Both estimates got all 19 agreed orders, including the 16 clear
ones. For Rust at N = 524,288 and Q = 192 one core favoured the
scan by about 0.21 ms and the other favoured sorting. The estimate
gave the same winner on each core. It matched 308 of 314 unanimous
held decisions and recovered five of nine sole winners. See
[changes of winner](SWITCHES.md) for the comparison between Q = 2
and Q = 512.

```sh
python3 -B -m experiments.locality.trial_replay --thresholds > queries.json
python3 -B -m experiments.locality.trial_worker --thresholds > queries-worker.json
python3 -B -m experiments.locality.trial_limits --thresholds > queries-limits.json
```
