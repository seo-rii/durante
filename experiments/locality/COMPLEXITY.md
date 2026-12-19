# Large algorithm gaps and different builds

[Feedback](FEEDBACK.md) put the faster algorithm first in all 12
comparisons on these cases. Comparing builds of the *same* algorithm
was harder. Five such pairs had a clear gap on both native worker
CPUs. Feedback picked the faster build in three of them.

## Programs

Each problem has GCC C++20 (`-O2 -static`) and Rust 2024 (`-O`)
builds of both methods. The [v15 prices](model.json) are the same
for every input and executable. The client, cases, expected outputs
and binaries were fixed before measurement.

* [Common](common.py) finds the longest common subsequence of two
  uppercase strings, each of length 1,024, 4,096 or 8,193. Compare
  single-row dynamic programming with 64-bit packed rows. The largest
  size requires a partial final word. An independent check finds an
  increasing sequence of matching positions.
* [Connectivity](connectivity.py) adds 4,096, 32,768 or 131,072
  stations and issues 16 queries per step. Both disjoint-set
  implementations merge by size. One also halves the path to a root
  during lookup. The oracle uses the highest bit where a station
  index differs from the number of open stations to identify its
  component.

## Timing results

There were 576 [direct launches](trial_replay.py) across 24 cases.
Each CPU (0 and 2) ran each case eight times natively and twice per client.
Score the first reading against the median of the seven later native
runs on that CPU. The [worker clock](trial_worker.py) uses three
native Aonohako runs per CPU at 2,048 ms. All completed. Hold out
the first and use the mean of the next two as reference. The two
comparisons use identical direct estimates.

All 12 method pairs had a gap of at least 1.25× in the same direction
on both CPUs for both references. The build column applies this
criterion to the same method and input across GCC and Rust. Count
a hit only if both CPUs agree with the reference. The final columns
require each method ratio or individual time to be within a factor
of 1.30 on both CPUs.

| Reference | Reading | Method order | Clear build order | Method ratio | Time |
| --- | --- | ---: | ---: | ---: | ---: |
| Direct | Native | 12/12 | 7/7 | 12/12 | 24/24 |
| Direct | Control | 12/12 | 5/7 | 9/12 | 8/24 |
| Direct | Feedback | 12/12 | 5/7 | 6/12 | 12/24 |
| Worker | Native | 12/12 | 5/5 | 12/12 | 24/24 |
| Worker | Control | 12/12 | 3/5 | 7/12 | 1/24 |
| Worker | Feedback | 12/12 | 3/5 | 4/12 | 4/24 |

For length 8,193 the worker means for the single-row program were
168.4 and 162.7 ms for GCC, 119.6 and 118.6 ms for Rust. Feedback
favored GCC at 60.3 ms over Rust at 86.8 ms. It still preferred
the packed implementation in each language. For the largest network
without path halving, Feedback estimated 124.7 ms for GCC against
worker means of 126.0 and 124.7 ms. With halving, the estimate fell
to 10.9 ms against 17.9 and 17.7 ms.

On all 16 adjacent size comparisons Feedback correctly detected
which input took longer. Direct instrumented CPU time was 13.41 s
for Feedback and 12.53 s for the control. On 23/24 cases the largest
of four Feedback estimates was within 1% of the smallest.

## Deadlines

The 1,152 native worker runs cover eight limits doubling from 16 to
2,048 ms, the same grid as [Sustained](SUSTAINED.md). Reserve the
first vote per CPU at each limit. The other four agreed on 190 of
192 decisions. Eight method pairs contributed 16 decisions where
only one solution finished. Both verdicts must match at that limit.
Counts are CPU 0 / CPU 2.

| Reading | Matches of 190 | Missed timeouts | False timeouts | Sole winner of 16 |
| --- | ---: | ---: | ---: | ---: |
| First worker | 190 / 190 | 0 / 0 | 0 / 0 | 16 / 16 |
| Control | 181 / 181 | 9 / 9 | 0 / 0 | 10 / 10 |
| Feedback | 183 / 183 | 7 / 7 | 0 / 0 | 12 / 12 |

All four missed sole winners were cases where Feedback let both
methods finish. These comparisons evaluate the fixed diagnostic
clock on two programs. They give no universal conversion from
estimated time to a native deadline.

## Replay

Run from the Durante root to inspect the archived comparisons.

```sh
python3 -B -m experiments.locality.trial_replay --complexity
python3 -B -m experiments.locality.trial_worker --complexity
python3 -B -m experiments.locality.trial_limits --complexity
```
