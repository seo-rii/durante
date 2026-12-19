# Bounds checks and dependent loads

This is a diagnostic experiment. Both clients use the **same** Milan
prices, the default runtime flags and plain instruction and REP counters.
The experimental source changes which sampled address dependencies can
be recognized. Keep the candidate separate from the accepted v15 client
identities and all worker verdicts.

## A separate transfer check

The preceding [device comparison](DEVICE.md) exposed unsigned 64-bit
array lookups on a relabeled cycle in a Rust program. Its timings
informed the investigation. Keep that evidence separate from the
following measurements.

Freeze both GCC 14 client libraries and the inputs before timing.
Use five fresh executable files, four layouts and four lengths. Here
each node stores an unsigned 32-bit index. Each of 65,537 starting
queries follows 193 edges. The input contains the dimensions and
the successor array. Programs check every edge before the timed loop
and fold the answers in the same order. The CPU clock includes launch,
input validation and output. Verify all answers independently by
adding the distance at once in the inverse permutation.

* Compare C++20 vector access with and without a check at each step,
  built with GCC and Clang. Also run a Rust 2024 version with ordinary
  safe indexing. Keep the full input check in all five programs.
* Test 4,096, 32,768, 131,072 and 491,520 vertices. Visit entries in
  order, shuffle within 1,024-entry tiles, alternate between 64 stripes,
  or shuffle globally. All four layouts have exactly one cycle.
* On each of CPUs 0 and 2 run ten native trials per executable and input.
  Rotate five build positions in a Williams design and reverse the
  second half. For each client collect two interleaved trials, swapping
  order in the second round. Reverse the case and within-pair orders
  on the other CPU. Use ASLR and file stdin throughout.
* Score the first estimate per arm and CPU against all ten native trials.
  Use the second estimate only for repeatability and measurement cost.
  Report all 80 absolute times. Compare each non-linear layout with
  linear traversal at the same size and build. Keep the 60 ratios,
  including the two unchecked builds. Also compare checked and unchecked
  C++ on identical inputs in all 32 pairs.
* For each comparison record the worse error factor across both cores,
  counts within 1.30, order on disjoint native ranges, and detection of
  at least 2× and 4× differences. Count cases below each threshold and
  disagreements separately. No calibration uses these samples.

## What transferred

The initial candidate recognizes a self-fed read separated from the
back edge by a register comparison. This explained the original Rust
64-bit ring. It missed **every** serial pair in the separate 32-bit
study, just like the control. For example, a compiler can copy a 32-bit
result into a new index register before comparing it, or unroll several
identical loads under one latch. On 30 of the 32 C++ pairs the first
candidate predicted a factor of at least two despite both native ratios
falling below that threshold.

An expanded candidate follows the verified copy, distinguishes narrow
writes and accounts for identical unrolled loads. It considers conflicts
on repeated aligned strides and address readiness in a split loop.
It uses the same prices. We reran the full experiment with fresh CPU
references on each core. These are **development** results for that
candidate. We excluded an earlier expanded run that shared CPU 2
with another benchmark. Both cores were rerun separately, including
the native references and the control. The controls are specific to
each experiment.

| Both cores | Initial control | Initial candidate | Second control | Expanded candidate |
| --- | ---: | ---: | ---: | ---: |
| Absolute time within 1.30 | 21/80 | 21/80 | 21/80 | 68/80 |
| Layout ratio within 1.30 | 31/60 | 31/60 | 31/60 | 44/60 |
| Checked / unchecked ratio within 1.30 | 1/32 | 1/32 | 1/32 | 26/32 |
| Separated layout orders | 24/30 | 24/30 | 24/29 | 29/29 |
| Separated C++ access orders | 2/2 | 2/2 | 1/1 | 0/1 |
| Layout changes reaching 2× detected | 0/22 | 0/22 | 0/22 | 21/22 |
| Layout changes below 2× kept below | 36/36 | 36/36 | 34/34 | 30/34 |
| Layout changes reaching 4× detected | 0/5 | 0/5 | 0/5 | 5/5 |
| CPU seconds for the 320 measured launches | 35.266 | 35.249 | 45.642 | 45.622 |

Four of the 60 second-round layout comparisons disagreed across cores
at 2×. The table counts them in the ratio results. The threshold rows
each use only the comparisons on the indicated side on both cores.
The worst within-core repeat factors for the two expanded-study arms
were 1.020 and 1.008 rounded up. Repeatability alone says little about
prediction error. The total measurement times only support within-study
comparisons. Never compare the two runs as if host load were constant.

The first 65,537 queries do not cover the whole array for every layout
at the two largest sizes. Sequential traversal there touches 65,729
distinct entries during queries. The [next study](ORBIT.md) removes
this difference in coverage and varies chain length.

## Reproduction

From the repository root use the commands below to verify the archives,
compute the full per-build metrics and check answers by binary lifting.

```sh
python3 -B -m experiments.locality.guard_walk
python3 -B -m experiments.locality.guard_walk --expanded
python3 -B -m unittest experiments.locality.test_guard_walk
```

Use `--register NEW.json.gz` for a fresh build and answer check.
For a new measurement add `--capture OUT.json.gz --drrun PATH --base LIB1 --plus LIB2`.
Use the exact untagged libraries named by the study's SHA-256 digests
and equal-length absolute paths. The tool pins the two cores, checks
binaries and answers, and refuses to replace an existing capture.
A new capture has its own identity. Preserve the frozen archive.
