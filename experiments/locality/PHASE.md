# One measurement on the Phase client

This acquisition used the ordinary instruction, REP, locality
and activity counters. The [local command](TRIAL_RUN.md) now pins
a later client. The fixed Phase client used here has SHA-256
`f5845e1d2366d515e8d3b87609dfdad3bcc40b7c0ebd451a72d358095d7c2446`.
It uses the original [v15 prices](model.json) on every program. It
has no worker installation identity. All verdict comparisons here
are offline diagnostics.

Phase tracks reuse of a base pointer by several independent reads,
a wide reload of narrow stores, and how much of an earlier write
sweep other counters already cover. All three use local machine
instructions or samples on the executing thread. See the
[comparison with the earlier clients](CANDIDATES.md) for the original
480 cases and the historical Milan checks.

## How to reproduce the comparison

Run these commands at the Durante root, using a new name for the viewer.
The commands use the recorded data, require no network access and do
not execute submissions.

```sh
python3 -B -m experiments.locality.phase_summary --brief
python3 -B -m experiments.locality.phase_summary > phase.json
python3 -B -m experiments.locality.trial_view --phase phase.html
python3 -B -m unittest experiments.locality.test_phase_replay experiments.locality.test_phase_summary
```

The viewer has separate pages for direct launches and worker receipts.
Each row compares the same two programs or inputs on both logical CPUs.
Use it to inspect a wrong prediction and change the simulated limit
without recollecting the counters.

## What was held back

The two builds and their price table were fixed before the first timing
of the five new problems. The registered sources, executable hashes,
generator, stdin, answers, worker requests, model and timer stayed
fixed throughout the capture. See [skyline](SKYLINE.md),
[divisor](DIVISOR.md), [tiles](TILES.md), [radius](RADIUS.md)
and [reach](REACH.md). These 240 cases test transfer to new problems.
They share a host and toolchains with earlier cases.

For the older problems [replay](phase_replay.py) interleaved fresh
control and Phase runs. It reused only the independent native
[C timer](TRIAL_CLOCK.md) observations, checking the case, exact
program, CPU, host, outputs and schedule. The first three rows below
are development data for Phase, even where they were once a test of an
earlier client.

| Group | Panels | ELF and input pairs | Native timer runs | Metered runs |
| --- | ---: | ---: | ---: | ---: |
| Development | 11 | 1,244 | 23,104 | 9,952 |
| Transfer | 5 | 360 | 5,760 | 2,880 |
| Extension | 3 | 144 | 2,304 | 1,152 |
| Memory controls | 3 | 56 | 896 | 448 |
| Five new problems | 5 | 240 | 3,840 | 1,920 |

Each estimate uses just one measurement. Compare the first reading
from each core to the median of its later native runs. Use the same
target for the first native run. To count a correct order, both targets
must favor the same answer by at least 1.25× and both readings must
select it. A time or ratio within 1.30× must fall between 1/1.30 and
1.30 times its reference on **each** core. To measure repeatability,
take the maximum divided by the minimum of the four estimates for the
same ELF and input, including the second run on each CPU. All runs
leave address randomization on.

The worker comparison uses 248 byte-preserving [transfer cases](TRIAL_LIMITS.md),
all 144 extension cases and the five new problems. At every limit the
first native vote on each CPU is set aside. The four later votes must
agree for a reference decision. A sole winner requires one method to
pass and the other to time out at that same limit. The separate CPU
time comparison requires all six attempts to finish at 256 ms. It
uses the first worker time against the mean of the next two on each CPU.
The direct timer and both estimates use those same worker targets.

## Earlier programs on the same client

The order column uses clear comparisons only. The ratio column keeps
all pairs, even when the reference cores disagree on the direction.
The CPU row in each group is one more native measurement.

| Group | Reading | Method order | Method ratio | Input order | Input ratio | Absolute time |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Development | CPU | 306 / 313 | 508 / 626 | 536 / 550 | 1,077 / 1,432 | 1,006 / 1,244 |
| | Control | 244 / 313 | 207 / 626 | 468 / 550 | 915 / 1,432 | 390 / 1,244 |
| | Phase | 289 / 313 | 385 / 626 | 539 / 550 | 1,091 / 1,432 | 745 / 1,244 |
| Transfer | CPU | 92 / 97 | 118 / 180 | 366 / 380 | 382 / 612 | 266 / 360 |
| | Control | 91 / 97 | 103 / 180 | 371 / 380 | 407 / 612 | 145 / 360 |
| | Phase | 91 / 97 | 106 / 180 | 371 / 380 | 405 / 612 | 144 / 360 |
| Extension | CPU | 58 / 59 | 58 / 72 | 143 / 143 | 162 / 228 | 123 / 144 |
| | Control | 59 / 59 | 42 / 72 | 143 / 143 | 185 / 228 | 92 / 144 |
| | Phase | 59 / 59 | 55 / 72 | 143 / 143 | 185 / 228 | 97 / 144 |

For the extension, Phase picked the faster build in 52/53 clear
comparisons, up from 40/53 for the control. The method slowdown count
at 2× rose from 17 to 19 of 27. In transfer, just 5/14 twofold method
gaps were detected by either client. One run per CPU found 7/14.

## Controlled memory tests

[Forwarding](FORWARDING.md) and [fanout](FANOUT.md) test load
dependencies. [Sweeps](SWEEPS.md) tests first writes. For these
comparisons, use all eight native runs per CPU for a median. All
56 controls produced identical Phase estimates across both cores
and repeats. The separate [step test](test_phase_replay.py) adds
instructions after an unchanged fill. Of 36 successive increases,
four failed to increase estimated time in the control and six in an
intermediate client. In Phase all 36 increased. In one 8 MiB case
adding about 9.44 million instructions of repeated reads increased
the estimate from 3.754 to 4.600 ms. The intermediate client let
those reads cancel earlier writes and reduced it to 3.166 ms.

## Independent direct comparison

Each of the five new problems supplied two methods, two compiler
or language builds and 12 inputs. The two readings agreed much
more often on order than on the size of a gap.

| Comparison | Clear pairs | Order CPU | Order Phase | Ratio CPU | Ratio control | Ratio Phase |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Method | 62 | 62 | 62 | 117 / 120 | 62 / 120 | 62 / 120 |
| Input | 160 | 160 | 160 | 350 / 364 | 290 / 364 | 288 / 364 |
| Build | 95 | 95 | 95 | 114 / 120 | 89 / 120 | 92 / 120 |

The control also chose all the clear orders correctly. Among 114
pairs where the native medians agreed on a winner regardless of gap,
one CPU reading on each core picked 108 winners on both cores,
the control 107 and Phase 108. Of 29 twofold method gaps the
respective counts were 26, 20 and 20. Among the other 91 pairs,
88, 84 and 85 stayed below that threshold on both readings.
The worst cost of choosing the predicted winner with Phase was
1.25× the faster method, rounded to two decimal places.

In absolute time the three readings were within 1.30× on 206,
128 and 125 of 240 cases. Using each native round in turn as the
reserved one put Phase between 121 and 125. Phase used 85.18 seconds
of instrumented child CPU against 80.44 for its paired control.
For [radius](RADIUS.md) the client found all 20 clear orders but
missed all four 2× method gaps. [Equal-work floating-point
controls](FP_UNITS.md) investigate this limitation separately.

One acquisition of radius stopped after a killed child. All 1,152
launches for that problem were repeated from the unchanged source
snapshot. Only the complete acquisition contributes to any score.

## Worker CPU time and the actual time limit

We collected 11,520 new native verdicts on the five problems and
reused 18,816 on seven earlier problems. All CPU receipts selected
`wait_rusage`. The independent time measurement below is the first
256 ms worker trial. Both estimates use their first direct reading.
The ratio and time columns use the 1.30× criterion on both CPUs.

| Group | Reading | Clear order | Ratio | Time | Decisions, CPU 0 / CPU 2 | Sole winner, CPU 0 / CPU 2 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Five new problems | Worker | 49/49 | 104/120 | 224/240 | 1,861 / 1,862 of 1,869 | 67 / 67 of 69 |
| | Control | 49/49 | 89/120 | 27/240 | 1,715 / 1,715 | 36 / 36 |
| | Phase | 49/49 | 88/120 | 28/240 | 1,715 / 1,715 | 36 / 36 |
| All twelve | Worker | 150/153 | 243/316 | 548/632 | 4,838 / 4,823 of 4,861 | 120 / 115 of 126 |
| | Control | 153/153 | 208/316 | 214/632 | 4,624 / 4,624 | 68 / 68 |
| | Phase | 153/153 | 221/316 | 236/632 | 4,636 / 4,637 | 73 / 73 |

The five new problems expose the gap between getting the order right
and discriminating at the same deadline. All 154 Phase errors on each
core missed a timeout. The later worker clock exceeded the later
direct timer by a median 1.228 ms. A different clock can matter as much
as the chosen meter on these short runs.

Among all twelve problems, the two Phase readings agreed with the four
later votes at 193/306 limits less than 1.25× away from the worker time,
233/311 between 1.25× and 1.50×, 466/498 between 1.50× and 2× and
3,112/3,114 at 2× or more. The same counts for the first worker votes
were 256, 305, 497 and 3,114. A further 195 limits had split votes.
See [the growth and margin checks](GROWTH.md) for the denominators
and the [Arithmetic replay](ARITHMETIC.md) for the later version.
