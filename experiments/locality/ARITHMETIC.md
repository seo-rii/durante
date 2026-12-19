# Arithmetic on a fixed client

[Phase](PHASE.md) assigned almost the same cost to multiply and
square root on a [controlled sequence](FP_UNITS.md) with equal
instruction counts. This client adds a short register dependency
analysis for scalar and packed floating-point operations. The
arithmetic unit has a latency and an issue interval. Independent
work can overlap, and division and square root share a unit. The
[price table](model.json) and counter format are unchanged.

The GCC 14 client SHA-256 was
`689974fb0a6af11f3a83ec3a868234c2a8190d09e491ec3d11901ebec601b8a3`.
We fixed this library, the control, sources, inputs, expected answers,
toolchains and schedules before measuring [fractions](FRACTIONS.md)
and [newton](NEWTON.md). Both problems use C++20 with GCC and Clang.
Earlier programs now provide regression evidence only.

## Direct measurements

For each of 96 new executable and input pairs we used eight native
runs per core and two metered runs per client per core, 2,304 launches
in total. Keep the first native time and compare with the median of
the next seven. Score the first reading from each client against the
same target. The order columns require both CPUs to agree on the
direction. The last two count values between 1/1.30 and 1.30 times
the reference on both cores.

| Reading | Order, all 48 | Order, gap ≥1.25× | Ratio | Time |
| --- | ---: | ---: | ---: | ---: |
| Native | 47 | 35/35 | 48/48 | 96/96 |
| Control | 47 | 34/35 | 17/48 | 44/96 |
| Arithmetic | 36 | 35/35 | 20/48 | 71/96 |

All 96 groups of four estimates stayed within 1% of each other with
address randomization on. The instrumented programs used 25.37 CPU
seconds in total against 24.56 for the control, a 3.31% increase.
The cost averaged 8.88 times the matched native time, including the
launcher. A lower error on absolute time can coexist with worse
ordering on near ties. On these cases Arithmetic reversed 12 of the
13 smaller gaps on both cores.

The 28 previously measured panels contributed 16,608 new metered
runs with their original direct timer references. On the 32 equal-work
controls, Arithmetic detected all 16 twofold gaps between multiply
and divide or square root, up from zero. At a fixed operation it
detected 14/16 dependency slowdowns, up from 12/16. On the five
Phase problems the time score rose from 125 to 135 of 240 and the
clear order count stayed at 62/62. One limitation is a sequence of
short loops in which an integer result can feed the next floating-point
input. The [Feedback study](FEEDBACK.md) tests this case.

## Worker comparison

The two new problems added 4,608 real Aonohako native votes. We
checked each program at eight deadlines from 2 to 256 ms, three
times on each CPU. [The worker protocol](TRIAL_LIMITS.md) uses the
first vote per CPU as a test reading. The four later votes have to
agree. Time comparisons use the mean of the two later 256 ms runs
on the corresponding core. All requests completed at that limit.
Each receipt selected `wait_rusage`.

| Scope | Reading | Clear order | Ratio within 1.30× | Time within 1.30× | Decisions on CPU 0 / CPU 2 | Sole winner on CPU 0 / CPU 2 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Two new problems | Worker | 29/29 | 43/48 | 91/96 | 742 / 746 of 750 | 6 / 6 of 8 |
| | Control | 28/29 | 21/48 | 11/96 | 680 / 680 | 1 / 1 |
| | Arithmetic | 29/29 | 20/48 | 38/96 | 703 / 703 | 1 / 1 |
| All 14 problems | Worker | 179/182 | 286/364 | 639/728 | 5,580 / 5,569 of 5,611 | 126 / 121 of 134 |
| | Control | 181/182 | 229/364 | 225/728 | 5,305 / 5,304 | 69 / 69 |
| | Arithmetic | 182/182 | 243/364 | 280/728 | 5,351 / 5,351 | 74 / 74 |

Arithmetic missed 243 timeouts and predicted 17 extra ones on each
core. The separate [margin check](GROWTH.md) omits the top limit
and requires both readings to be correct. Arithmetic matched 3,578 of
3,584 unanimous decisions at least 2× from the limit. The first native
votes matched all 3,584. In the closest group the counts were 224
and 303 of 361. Another 205 of these closest decisions had split
references. A large aggregate share of matches can hide the much
weaker performance at deadlines separating two solutions.

## Replay

Run from the Durante root. These commands use recorded data only.

```sh
python3 -B -m experiments.locality.trial_replay --arithmetic > arithmetic-new.json
python3 -B -m experiments.locality.phase_summary --arithmetic --brief
python3 -B -m experiments.locality.trial_view --arithmetic arithmetic.html
python3 -B -m unittest experiments.locality.test_phase_summary experiments.locality.test_phase_replay
```

See [candidate comparisons](CANDIDATES.md) for the earlier Milan
and local cases. These are offline measurements with a bare client.
