# Conditional sums on contiguous arrays

## Question

Can a single ordinary measurement distinguish predictable scans from
longer patterns with the same number of true outcomes and transitions?
A short history could give the three unsorted cases very similar
charges even if a CPU learns some patterns better than others.

Freeze the [registration](scan-inputs.json.gz) before collecting
timings or inspecting machine code. Fix the ordinary prices, clients
and runtime settings before measuring. Keep all four builds even if
a compiler turns the two source methods into equivalent loops.

## Task

Read little-endian unsigned 32-bit words. The header gives n and q,
followed by n values and q limits. For each limit t, sum the squared
excess (x − t)² over values x greater than t. Print the sum over all
limits modulo 2⁶⁴ as decimal with a newline.

Compile [one C++20 source](scan.cpp) with GCC and Clang at
`-O2 -static`. The `if` version adds a term only when x exceeds t.
The `mask` version clears nonpositive differences with an unsigned
mask and always adds the square. Each version processes values from
left to right for each limit. Both use unsigned arithmetic and widen
before multiplication. Allow the compiler to choose branches,
conditional moves, vectorization or any other ordinary optimization.

* Use n = 8,192, 65,536 and 524,288. The arrays occupy 32 KiB, 256 KiB
  and 2 MiB. Set q = 2²⁴ / n, giving 16,777,216 visits per execution.
* Take every rank from 0 to n − 1 once and multiply by S = 4,096.
  For divisor d = 2 or 8, choose m = n / d. At zero-based pass i,
  use t = (n − m − 1)S + (17i mod S). The same m ranks contribute
  on every pass, with a different excess on each pass.
* For each n and d, generate four orders of the same multiset. Start
  with ascending order. The other three interleave the lower and
  upper ranks, preserving ascending order within each group. Vary the
  period of the comparison results across 64, 2,048 and n elements,
  labeled `short`, `long` and `mixed`. Each period starts with a false
  outcome and ends with a true one.
* For each d, split 64 − 64/d false outcomes and 64/d true outcomes
  separately into 64(d − 1)/d² positive run lengths per side using
  uniformly sampled interior cuts. Use seed 0xa43149b7 XOR d. To
  construct a period P, repeat each list P/64 times, shuffle each in
  turn with seed 0xa43149b7 XOR P XOR d and alternate false and true
  runs. Repeat that period n/P times. All three orders have identical
  histograms of false and true run lengths and 2n(d − 1)/d² circular
  transitions. The mixed pattern is a constrained shuffle.
* The generator uses sums of consecutive integers and squares for
  the m positive differences jS − (17i mod S), with 1 ≤ j ≤ m. The
  [independent checks](test_scan.py) expand every difference and
  square in sorted order, verify both ascending substreams for each
  permutation, and check the periods, transitions and run lengths.
  Registration verifies the expected answer on all 96 combinations
  of an executable and input.

## Measurement and scoring

Use the [shared protocol](walk_measure.py) with ASLR, file input and
both cores. Include startup, allocation, input, output and cleanup.
On each core run all 96 combinations natively eight times. For each
input keep builds adjacent in a Williams square and its reverse.
Each build occupies each position twice and each ordered neighboring
pair appears twice. Rotate input order between native rounds. Then run
each client twice, exchanging which runs first. Reverse the order on
CPU 2 relative to CPU 0. This yields 1,536 native and 768 metered
launches. Use the first prediction on each core for accuracy and both
predictions for repeatability and measurement cost.

Report 96 absolute times, 48 method ratios (mask / if), 72 period
ratios (long / short, mixed / long and mixed / short), 24 mixed /
sorted ratios and 48 selectivity ratios (one eighth / one half).
Break down methods by compiler and periods by build. Use CPU medians
and require a factor within 1.30 on both cores for a hit. Score stable
order only when the native ranges are disjoint in the same direction
on both cores. Report detection of 2× and 4× differences and the
corresponding fractions correctly below each cutoff. For method
choice, compare the first native reading and first prediction with
the same later seven native measurements per core.

The period comparisons hold the source-level branch frequencies,
transition counts, run histograms, arithmetic work and sequential
access pattern fixed. Real instruction streams can still differ
between methods or compilers. Input costs vary with n and a timing
difference alone cannot identify the underlying CPU mechanism.

Replay the archive from the repository root with
`python3 -B -m experiments.locality.scan`. Append `--register` and
a fresh path to regenerate the registration. Verify the inputs,
pairings and schedule with
`python3 -B -m unittest experiments.locality.test_scan experiments.locality.test_walk_measure`.

## Frozen outcome

The [2,304 launches](scan.json.gz) compare the GCC 14 control with
`REPAIRED` under the original prices. The candidate focuses on address
dependencies. The two clients got the same totals below.

| Comparison | Ratio within factor 1.30 | Stable order | At least 2× | Kept below 2× |
| --- | ---: | ---: | ---: | ---: |
| Mask / if | 28/48 | 4/4 | 2/2 | 39/46 |
| Period changes | 59/72 | 1/8 | 0/4 | 68/68 |
| Mixed / sorted | 21/24 | 4/4 | 2/2 | 18/22 |
| One eighth / one half | 41/48 | 2/2 | 1/1 | 39/47 |

Absolute times were within 1.30 on both cores in just 21/96 cases.
Medians of the worst-core factors were 1.47. With the later seven
native readings as a separate reference the first native measurement
got 37/48 method ratios within 1.30 and both clients got 29/48. Of
44 agreed method orders, the first native times got 36 and both
clients got 37. Metered CPU time for 384 launches per arm was
24.285 s and 25.458 s (+4.8%).

Pooling the period results hides the main failure. Each of the other
three builds contributed 18/18 ratio hits. The GCC conditional
contributed just 5/18 and all eight stable order comparisons.
For 524,288 elements at one half, CPU 0 took 13.6 ms on the short
period and 54.9 ms on the mixed input. CPU 2 took 14.1 and 56.1 ms.
The first candidate estimates on CPU 0 were 68.7 and 66.0 ms. Matching
how often a branch changes direction is insufficient to price its
predictability. Neither clock nor program here identifies individual
hardware mispredictions.
