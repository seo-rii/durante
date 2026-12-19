# Predecessor searches in a tree and a vector

## Protocol

Freeze this task and its input registration before collecting timings
or inspecting the generated machine code. Fix both clients and the
ordinary prices before the first timed run. Do not choose prices or
runtime options for this problem. This study checks sensitivity to
query order when the collection, index construction and answers for
individual queries stay fixed.

Read little-endian 32-bit unsigned words. The header contains the key
count n and query count q, followed by n distinct keys in insertion
order and q queries. For each query x, find the greatest key no larger
than x. Return zero if no key qualifies. Print the sum of each answer
times its one-based query number modulo 2⁶⁴, as decimal with a newline.
Include input validation, index construction, queries, output, cleanup
and process startup in every run.

* Build [the solver](lookup.cpp) with GCC and Clang in C++20 mode at
  `-O2`. Compare `std::set::upper_bound` with `std::upper_bound` on a
  sorted vector. Give all four executables identical input bytes.
* Use n = 2,048, 8,192, 32,768, 65,536 and 131,072, with q = 196,608
  throughout. Let d be the floor of (2³² − 1) divided by (n + 1). The
  keys are d, 2d, …, nd. Shuffle them once per size using seed
  0x1e5a26b7 XOR n. Keep insertion order identical across layouts.
* For each size, distribute queries over all n + 1 possible predecessor
  ranks, including both endpoints 0 and 2³² − 1. Alternate exact and
  half-gap offsets before sorting. Use the same multiset in ascending
  order, descending order, ascending blocks of 1,024 queries shuffled
  within each block, and a full shuffle. Use seed 0x1e5a26b7 plus n for
  each shuffle of queries.
* Separately take one rank near the center of each of 64 equal key
  ranges. Use each of the 64 query values exactly 3,072 times. Compare
  ascending order with a full shuffle. The two comparisons between
  the full and repeated sets at each size and build measure changes
  in query distribution. Keep them separate from the order tests.
* Use integer division by d to compute expected answers, capping the
  rank at n. Independently verify every query with a binary search
  over the sorted input and check every binary against each of the 30
  answers. Pin the source, commands, binaries, inputs and answers in
  [the registration](lookup-inputs.json.gz).
* Use the [shared direct measurement protocol](walk_measure.py) on CPU
  0 and CPU 2. Enable ASLR. On each core run all 120 combinations
  eight times natively. Keep builds adjacent per input and use a
  Williams square and its reverse so every build appears twice in
  each position and every ordered neighboring pair occurs twice per
  input. Then run each client twice with alternating first positions
  and reverse the orders on CPU 2. This gives 1,920 native and 960
  metered launches. Use the first estimate on each core for accuracy
  and both for cost and repeatability.
* Score 120 absolute times, 60 algorithm choices, 60 full-range order
  changes, 20 repeated-set order changes and 40 distribution changes.
  Also report the 20 full shuffles within the full-range comparisons
  and order results per build. Compute ratios using native CPU medians.
  Count a factor within 1.30 only if both cores meet it. Score stable
  orders where native ranges are disjoint on both cores in the same
  direction, and classify 2× and 4× slowdowns using the same criteria
  as [the all-starts study](ORBIT.md). For choices compare the first
  native reading and the first prediction against the same later
  seven native readings on each core.

Replay the archive with `python3 -B -m experiments.locality.lookup`
from the repository root. To recreate the registration, append
`--register` and a fresh output path. Run
`python3 -B -m unittest experiments.locality.test_lookup experiments.locality.test_walk_measure` to verify
the samples and schedule.

The task holds query multiplicity fixed within each order test, but
a CPU can respond to both branch history and memory reuse. A change
in total time alone cannot attribute the effect to either mechanism.
The two data structures also differ in build cost and memory layout.

## Frozen outcome

The [2,880 launches](lookup.json.gz) compare the control with
`COMBINED` using the [shared protocol](TRIALS.md). Cells show
control → candidate where scores differ.

| Comparison | Ratio within factor 1.30 | Stable order | At least 2× | Kept below 2× |
| --- | ---: | ---: | ---: | ---: |
| Vector / tree | 21 → 22 of 60 | 42/42 | 15/28 | 21/30 |
| Three full orders / sorted | 40/60 | 20 → 19 of 25 | 0/6 | 51/52 |
| Global shuffle / sorted (subset) | 8/20 | 13 → 11 of 16 | 0/6 | 11/12 |
| Hot shuffle / hot sorted | 10/20 | 8/8 | 0/0 | 16/20 |
| Hot / full in matched order | 29/40 | 7/8 | 0/0 | 39/39 |

Both got 48/120 absolute times within factor 1.30. Median worst-core
factor was 1.36. Against the later seven readings both clients got
60/60 agreed method orders and 21/60 ratios. The first native readings
got 56 and 55 respectively. Client CPU time for 480 launches per arm
was 61.131 and 61.939 s (+1.3%).

At 32,768 keys, GCC tree queries took 17.5 and 17.9 ms on sorted
input and 43.8 and 43.2 ms on shuffled input. The candidate gave
20.3 and 21.0 ms on CPU 0. The vector estimates on that core went
from 7.3 to 14.2 ms, with native times of 10.6 and 23.9 ms.
The ordering across methods can therefore be right even when the
change within a method is almost invisible.
