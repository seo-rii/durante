# Longer runs on one fixed clock

How well does [Feedback](FEEDBACK.md) measure work that lasts tens
or hundreds of milliseconds? These three problems use the same client
and [v15 prices](model.json) as the [stream tests](SEQUENCES.md).
The worker grid extends to 2,048 ms so the largest programs can finish.
The estimate is independent of the grid.

| Problem | Sizes | Methods | Answer check |
| --- | --- | --- | --- |
| [Paths](paths.py) | 2,048, 4,096, 6,144 steps per axis | Row recurrence or independent cells along a diagonal | Central binomial coefficient modulo 1,000,000,007 |
| [Primes](primes.py) | Up to 4, 25, 80 million | Full array for odd numbers or segments of 32,768 flags | Count using distinct integer quotients |
| [Rolling](rolling.py) | 0.5, 3, 14 million readings | Monotone deque or block maxima for windows of 1,024 | Rescan when the peak leaves the window |

Each problem uses four static C++20 builds, one per method and
compiler (GCC or Clang). Primes uses `-O3`, the others `-O2`. The same
seed generates overlapping prefixes for Rolling. We registered the
programs, inputs and expected answers before taking timings.

## Ordering and scale

On each of CPUs 0 and 2 the [direct capture](trial_replay.py) took
eight native readings per case and two metered readings per client.
There were 864 launches in total. Compare the first reading with the
median of the last seven native times. The [worker comparison](trial_worker.py)
uses the first native Aonohako run at 2,048 ms and the mean of the
two later runs per CPU as its reference. All 36 cases completed all
six runs at that limit. Both comparisons use the same first estimates.

Count a method order only when both reference CPUs agree, with a
clear gap requiring at least 1.25× on each. Ratio uses all 18 method
pairs, including close calls. Time uses all 36 individual cases.
Both readings must get the order right or fall within a factor of
1.30 of the reference ratio or time, respectively.

| Reference | Reading | Order | Clear order | Ratio | Time |
| --- | --- | ---: | ---: | ---: | ---: |
| Direct | Native | 15/15 | 15/15 | 17/18 | 35/36 |
| Direct | Control | 15/15 | 15/15 | 12/18 | 8/36 |
| Direct | Feedback | 15/15 | 15/15 | 12/18 | 8/36 |
| Worker | Native | 17/17 | 15/15 | 17/18 | 34/36 |
| Worker | Control | 17/17 | 15/15 | 12/18 | 3/36 |
| Worker | Feedback | 17/17 | 15/15 | 12/18 | 3/36 |

All 24 adjacent size comparisons had a clear gap on both clocks.
Feedback ordered all 24 correctly. Even on these longer runs, good
ordering and repeatability left substantial errors in absolute time.
For example, at 80 million the GCC full sieve took 298.7 and 296.0 ms
on the two worker references. The segmented sieve took 67.9 and
66.7 ms. Feedback estimated 185.2 and 41.8 ms, preserving the roughly
4.4× speed ratio while underestimating both times.

The spread between the smallest and largest of four Feedback estimates
was below 1.001× on every case. Instrumented CPU time totaled 25.60 s
for Feedback and 25.59 s for the control.

## Native worker deadlines

The [worker protocol](TRIAL_LIMITS.md) ran all 36 programs and inputs
three times on each CPU at each of 16, 32, 64, 128, 256, 512, 1,024
and 2,048 ms. In 1,728 launches the four later verdicts agreed on
all 288 case and limit combinations. The first vote per CPU and the
first estimate per client per CPU were scored separately. A sole
winner requires one finish and one timeout for the same compiler,
input and limit. Ten distinct method pairs contributed 15 such
decisions. Counts are CPU 0 / CPU 2.

| Reading | Matches of 288 | Missed timeouts | False timeouts | Sole winner of 15 |
| --- | ---: | ---: | ---: | ---: |
| First worker | 288 / 285 | 0 / 3 | 0 / 0 | 15 / 14 |
| Control | 268 / 268 | 20 / 20 | 0 / 0 | 6 / 6 |
| Feedback | 268 / 268 | 20 / 20 | 0 / 0 | 6 / 6 |

Feedback predicted that both methods would finish in all nine missed
sole winner decisions. The [C++ and Rust comparison](COMPLEXITY.md)
uses the same limits and a different mix of methods.

## Replay

From the Durante root these commands use recorded data only.

```sh
python3 -B -m experiments.locality.trial_replay --sustained
python3 -B -m experiments.locality.trial_worker --sustained
python3 -B -m experiments.locality.trial_limits --sustained
```
