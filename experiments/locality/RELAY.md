# Independent and carried starts on the same ring

## Question

Can the ordinary client distinguish a long chain of dependent reads
from short segments that a CPU can overlap? The two programs visit
the **same successor indices in the same logical order**. They see
the same checkpoints, use the same inner loop and compute the same
checksum. One program can begin the next segment before the previous
endpoint is available.

Freeze [the registration](relay-inputs.json.gz) before inspecting
machine code or collecting timings. Fix both clients, the ordinary
prices and runtime settings before measurement. Keep this test separate
from [the all-starts comparison](ORBIT.md).

## Workload

* Use rings of 4,608, 73,728 and 589,824 vertices. Their successor
  arrays occupy 18 KiB, 288 KiB and 2,304 KiB. Use both numeric order
  and a single permutation shuffled with seed 0x194d8af3 XOR n.
  Reuse exactly the same ring at all segment lengths k of 4, 12,
  36 and 144. Choose 1,536, 96 and 12 laps respectively so each run
  executes 7,077,888 successor reads.
* Send unsigned little-endian 32-bit words. The header gives n, k
  and laps, followed by n successor indices and n/k checkpoints.
  Checkpoint j holds the vertex at offset j × k from the first vertex
  in ring order. Every endpoint equals the next checkpoint, including
  the handoff from the final segment to the first one.
* Build [the same C++20 solver](relay.cpp) with GCC and Clang at
  `-O2`. The carry build starts at checkpoint zero and keeps following
  the last result across segments and laps. The independent build
  reloads the checkpoint before each segment. Each build checks
  every input index and uses every checkpoint in the answer. For
  each segment, multiply its one-based ordinal across all laps by
  the one-based checkpoint and the one-based endpoint. Print the
  sum modulo 2⁶⁴ as decimal with a newline.
* The generator rotates the checkpoint list by one and sums the
  weights for all laps algebraically. [Independent tests](test_relay.py)
  follow the actual successor array from every checkpoint. They
  require every handoff to match, every vertex to appear exactly once
  per lap, and every segment length to yield the identical flattened
  trace. These checks prove equality of the two logical traversals
  for all laps. They also expand the checksum over every ordinal.
  Check all 96 solver and input combinations against the expected
  answers during registration.

## Measurement and scoring

Use the [shared protocol](walk_measure.py) with ASLR and file input.
Include process startup, parsing, validation, allocations, output
and cleanup. Run all 96 combinations eight times natively per core,
then twice under each client with exchanged first positions. Balance
the four builds in a Williams square and its reverse per input,
rotating the input order between native rounds. Reverse the schedule
on CPU 2 relative to CPU 0. The study comprises 1,536 native and 768
metered launches.

Report 96 absolute times and 48 comparisons of independent time divided
by carry time on identical input. Break down the latter by compiler
and by segment length. Compare random with linear order in 48 pairs
and adjacent lengths in 72 pairs, using longer divided by shorter.
Also keep these results per build. Use the first prediction per core
for accuracy and both predictions for measurement cost and
repeatability. Compare against the eight native readings per core
using medians for ratios. Require a factor within 1.30 on **both**
cores. Score stable order only on disjoint native ranges in the
same direction. Count 2× and 4× differences separately, including
classification of the pairs falling below each threshold. For the
choice of method compare first native and first predicted times
against the same later seven native readings per core.

The comparison isolates a change in data dependence at the source
level. Generated machine code, scheduling, register pressure and
physical cache placement can still differ. Longer segments keep the
total number of successor reads fixed but reduce checkpoint traffic
and checksum work. They also change the loop exit frequency.

Replay with `python3 -B -m experiments.locality.relay`. Append
`--register` and a fresh path to regenerate the registration.
Run `python3 -B -m unittest experiments.locality.test_relay experiments.locality.test_walk_measure`
for the independent checks.

## Frozen outcome

[Replay](relay.json.gz) compares the untagged GCC 14 control and the
`RESTART` candidate on the same guest builds. The latter was frozen after
studying the [checked walks](GUARD.md) and [all-starts queries](ORBIT.md).
Neither the two clocks nor the 22 price terms were fitted to the relay.
All 2,304 launches passed the output and receipt checks.

| Both cores | Control | Candidate |
| --- | ---: | ---: |
| Absolute time within factor 1.30 | 44/96 | 69/96 |
| Method ratio within factor 1.30 | 8/48 | 27/48 |
| Stable method order | 4/32 | 29/32 |
| Method difference ≥2×, correct direction and class | 0/15 | 8/15 |
| Method difference <2×, kept below | 31/31 | 31/31 |
| Method difference ≥4× | 0/3 | 0/3 |
| Layout ratio within factor 1.30 | 24/48 | 37/48 |
| Stable layout order | 25/29 | 29/29 |
| Layout difference ≥2× | 12/26 | 23/26 |
| Layout difference <2×, kept below | 19/20 | 19/20 |
| Adjacent length ratio within factor 1.30 | 35/72 | 41/72 |
| Stable adjacent length order | 2/3 | 2/3 |

Stable method order improved from 4/17 to 14/17 for GCC and 0/15 to
15/15 for Clang. By segment length the candidate scored 9/9, 12/12,
8/11 and 0/0, respectively. No length-144 comparison had disjoint
ranges on both cores. Two method pairs and two layout pairs had
disputed 2× labels. Using the *later seven* runs instead, both CPUs
agreed on the faster method in all 48 comparisons. First native times
chose it in 48, the control in 6 and the candidate in 39. Ratios
met the 1.30 criterion in 44, 8 and 28, respectively. A correct choice
can still miss a substantial difference in cost.

CPU time for 384 measured launches per arm was 36.244 s and 37.382 s
(+3.1%). The largest within-core factor between the two estimates was
1.009 or less for the control and 1.019 or less for the candidate.
These are whole process costs and estimates on one shared host.
They do not establish a universal charge for an independent read.
