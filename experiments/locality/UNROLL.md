# Fixed dependence with different loop lengths

## Question

What happens when exactly the same chain of dependent loads crosses
fewer loop branches? Can the sampler distinguish the cost of changing
the loop body from a change in which position it observes? Freeze
[these inputs and builds](unroll-inputs.json.gz) before measurement.
Use one pair of fixed clients with ordinary prices and runtime options
for all inputs.

## Assembly control

Build [the x86-64 SysV control](unroll.cpp) with GCC in C++20 mode at
`-O2 -static`. It reads and checks the input in C++, then calls a
fixed assembly loop. For U in 1, 2, 8 and 28, repeat the instruction
`movl (%r14,%rdi,4), %edi` U times, decrement the 64-bit loop count
and branch back while nonzero. Each load produces the next index.
This experiment controls instruction selection directly. Keep its
results separate from the [compiler-generated walks](GUARD.md).

Use little-endian unsigned 32-bit words. Supply n, a start vertex,
the number of reads and then the n links. Check all indices against n
and the read count for positive divisibility by U before entering the
loop. Print the last vertex as decimal with a newline.

* Use 6,144, 65,536 and 524,288 vertices. The links occupy 24 KiB,
  256 KiB and 2 MiB. Traverse 12,600,056 links on every input. This
  count is divisible by all four unroll factors and leaves a nonempty
  partial lap at every size.
* Use a single ring in ascending order and a second ring in shuffled
  order, starting at the first vertex of each. For each size seed the
  shuffle with 0x6138cd79 XOR n.
* On a third ring arrange adjacent pairs (2j, 2j + 1). Shuffle the
  lower and upper halves of the pair indices separately in that order
  with a fresh generator using the same seed. Interleave the two
  halves and check that neighboring pair indices differ by at least
  nine, including the wrap. Each within-pair step moves four bytes.
  Each step between pairs moves at least 68 bytes.
* Use the first vertex of this ring for `near-first` and the second
  vertex for `far-first`. These inputs differ only in their initial
  index. For both starts exactly half of the transitions span more
  than 64 bytes. A probe fixed at a single position of an even-length
  loop can see only one of the two classes. Report the sampled
  serial-far fraction separately where serial samples exist. A
  distance threshold alone cannot identify cache misses.
* Compute each answer by adding the read count to the starting
  position in the permutation modulo n. The [independent checks](test_unroll.py)
  follow the actual links to verify one full cycle, the partial lap,
  and all near and far steps. Registration checks every build against
  all 12 expected answers.

## Measurement and scoring

Use the [shared protocol](walk_measure.py) with ASLR and file input.
Include process startup, allocation, input, validation, output and
cleanup. Each core runs the 48 combinations natively eight times.
Keep the four builds adjacent per input, in a Williams square and
its reverse. Each build occupies each position twice and each
ordered neighboring pair appears twice per input. Rotate the inputs
between rounds. Then run both clients twice with exchanged first
positions. Reverse the orders on CPU 2 relative to CPU 0. This gives
768 native and 384 metered launches.

Score the first estimate on each core against the median native CPU
time and use both estimates for repeatability and measurement cost.
Report 48 absolute times and 36 comparisons of U > 1 divided by U = 1.
Break down those comparisons by U (12 each) and separately by ordinary
and alternating layouts (18 each). Also report 12 random / linear
ratios and 12 far-first / near-first ratios, with three of each per
build. Require a factor within 1.30 on both cores. Score stable order
when native ranges are disjoint in the same direction on both cores.
At 2× and 4×, score detection and classification below the threshold
separately. For the unroll choices compare the first native reading
and the first estimate against the same later seven readings per core.

The four builds see the same sequence of array indices for a given
input. Actual addresses can vary between launches. Unrolling changes
the instruction footprint, loop overhead and branch frequency even
though every load still depends on the one before it.

Replay with `python3 -B -m experiments.locality.unroll` from the
repository root. Append `--register` and a fresh path to reproduce the
registration. Verify the fixtures, contrasts and schedule using
`python3 -B -m unittest experiments.locality.test_unroll experiments.locality.test_walk_measure`.

## Frozen outcome

The [first measurements](unroll.json.gz) compare the GCC 14 control
with `REPAIRED` at the ordinary prices. All 1,152 launches passed.
The candidate samples a changing position in a uniform group. On the
24 alternating cases, across both cores, measured far fractions range
from 0.477 to 0.523 (rounded), compared with 0 to 1 for the control.
The true fraction is 0.5. This distinction matters even if two estimated
times happen to agree.

| Both cores | Control | Candidate |
| --- | ---: | ---: |
| Absolute time within factor 1.30 | 25/48 | 42/48 |
| U / U1 ratio within 1.30 | 9/36 | 28/36 |
| U2, U8 and U28 separately, each out of 12 | 6, 3, 0 | 12, 12, 4 |
| U / U1 below 2× and kept below | 19/36 | 30/36 |
| Ordinary / alternating subsets within 1.30 | 6/18, 3/18 | 14/18, 14/18 |
| Random / linear within 1.30 | 5/12 | 8/12 |
| Random / linear at least 2× | 5/8 | 8/8 |
| Random / linear at least 4× | 3/4 | 4/4 |
| Random / linear below 4× and kept below | 8/8 | 7/8 |
| Far-first / near-first within 1.30 | 6/12 | 12/12 |

All 36 unroll and 12 phase comparisons have overlapping native ranges
on at least one core or lack a common stable order. Both clients got the
eight stable random / linear orders and kept the four pairs below 2×
below it. Against the later seven native readings, first CPU ratios met
the 1.30 criterion for 36/36 unroll pairs, compared with 9/36 and 28/36.
CPU cost of 192 metered launches per arm was 17.749 s and 18.113 s.

The remaining error has a concrete example. Linear reads of 24 KiB
took 22.64 and 22.54 ms at U1 and 22.70 and 22.46 ms at U28. The first
candidate estimates on CPU 0 fell from 21.15 to 9.10 ms. The seven-bit
recurrence field saturates before accounting for all 28 loads. A later
development build covered the unpaid part for identical self-fed loads.
Against these same clocks a single new direct measurement per case met
the criterion for 48/48 times, 36/36 unroll ratios and 10/12 layout
ratios. This reused comparison cannot validate the fix on unseen inputs.
