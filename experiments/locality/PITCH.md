# Comparing interleaved recording channels

Can an ordinary measurement recover the effect of the distance
between successive reads of one channel? Does this change when each
access can require a bounds check? Use one fixed set of v15 prices
for all inputs, languages and traversal methods.

## Problem

An instrument records n frames on c channels. For each calibration
offset b, compare each channel against the same reference signal.
Channel j, numbered from one, contributes j times the sum over frames
of (sample − reference − b)². Sum these contributions over channels
and offsets. Print the unsigned total in decimal followed by a newline.

For channels [0, 5, 9] and [7, 6, 5], reference [1, 4, 8] and offsets
0 and 2, the unweighted errors are 3 and 11 for the first channel,
49 and 41 for the second. The total is 14 + 2 × 90 = 194.

Read little-endian unsigned 32-bit words. The first four are n, c,
pitch p and offset count q. Then come n reference words, q offsets
and nc recording words. Divide the channels into consecutive groups
of p. Store each group in order, one frame at a time, interleaving
its p channels within each frame. Thus p = 1 stores an entire channel
contiguously and p = c stores all channels of a frame together.

All dimensions are positive, n and c are at most 1,024, p divides c,
q ≤ 256 and ncq ≤ 2²⁴. Samples and reference values are at most
4,095 and offsets at most 31. Each squared difference fits in a
signed 32-bit word. The weighted total is bounded by
2²⁴ × 1,024 × 4,126², within unsigned 64-bit range.

## Implementations

Compile [pitch.cpp](pitch.cpp) with GCC at `-O2 -static` in C++20
mode and [pitch.rs](pitch.rs) with Rust 2024 at `-O`. Validate the
dimensions, values and exact input size before scanning. Both programs
visit offsets, then channels, then frames in the same order.

* In the plain C++ build, use subscripting. For a zero-based channel
  k and frame i the index is floor(k/p) × pn + (k mod p) + ip.
  The greatest possible index is (c/p − 1)pn + (p − 1) + (n − 1)p
  = cn − 1. The checked build uses the same index with `vector::at`.
* In plain Rust, start at the channel's first sample, take every
  p-th value with `step_by` and zip with the n reference values.
  The same index bound ensures at least n samples are available.
  The checked Rust build computes each index and uses ordinary
  bounds-checked subscripting. Both Rust variants use safe code.

These are source-level controls. The compiler can eliminate checks
or generate different loop shapes, including vectorized code.
Input decoding and startup are part of the measurement. Compare
methods within each language.

## Controls and oracle

* Use 768 channels of 128 or 1,024 frames. Recording sizes are
  384 KiB and 3 MiB. Use 128 and 16 offsets respectively, giving
  12,582,912 useful sample visits in every case.
* Use pitches 1, 2, 4, 8, 12, 16, 24, 32, 128, 256, 384 and 768.
  The distance between reads ranges from 4 to 3,072 bytes.
  Repack the same logical recording for each pitch at fixed n.
  Only the pitch field and storage order change. The sequence of
  values used in the computation and the answer remain fixed.
* The [generator](pitch.py) uses seed 0x2745c9b1 XOR n. Draw a
  12-bit reference per frame. Start the offsets with 0 and 31 and
  draw five bits for each remaining offset. Draw samples in channel
  order with 12 bits per sample. For each difference d between
  sample and reference, the sum over offsets equals
  qd² − 2d Σb + Σb².
* [Tests](test_pitch.py) decode groups as frames, transpose the
  channel and frame axes and compare every value with the contiguous
  recording. Recompute all distances directly at every offset.

## Measurement

Use the [four-build protocol](TRIALS.md). The 24 inputs and four
executables give 96 combinations, 1,536 native launches and 768
metered launches. Compare 48 checked / plain ratios by language and
88 non-unit / unit pitch ratios by build, length and pitch. Each
pitch ratio shares a baseline with ten other comparisons. These
ratios are correlated. A large stride can affect cache reuse,
prefetching and translation. Total runtimes alone cannot distinguish
the individual mechanisms.

Replay with `python3 -B -m experiments.locality.pitch` from the
repository root. Append `--register` and a fresh path to regenerate
the input manifest. Verify generator, oracle and shared schedule with
`python3 -B -m unittest experiments.locality.test_pitch experiments.locality.test_walk_measure`.

## Frozen outcome

The [2,304 launches](pitch.json.gz) used the [four-build schedule](TRIALS.md).
The candidate was fixed as `ADAPTIVE` before timing. A change in score
shows the control followed by the candidate.

| Comparison | Ratio within factor 1.30 | Stable order | At least 2× | Kept below 2× |
| --- | ---: | ---: | ---: | ---: |
| Checked / plain | 18 → 33 of 48 | 0/0 | 0/0 | 46 → 48 of 48 |
| Larger pitch / unit pitch | 60/88 | 8 → 22 of 24 | 0/0 | 81 → 76 of 88 |

For absolute times the control was within a factor of 1.30 on
39/96 cases and the candidate on 66/96. The largest
candidate change between repeat estimates was 0.162%. Child CPU
time for 384 metered launches per arm was 33.115 s and 34.645 s.

The later seven native readings agreed on 35/48 method orders.
First CPU measurements got 25/35, the control 27/35 and the candidate 26/35.
The respective method ratio counts within 1.30 were 48, 16
and 32 out of 48.

The increase in stable orders came with 12 false reports of a
twofold slowdown in the stride contrasts (seven with the control).
No two native method ranges were disjoint on both cores. For
1,024 frames the candidate got 14/16 stable pitch orders versus
4/16 with the control. The number of ratios within 1.30 rose
from 25 to 30 of 44 at 1,024 frames but fell from 35 to 30 at
128 frames. These counts measure the entire task including input.
The final few seconds of metered collection overlapped a separate
build on two other physical cores. Use the client cost as a
diagnostic only.
