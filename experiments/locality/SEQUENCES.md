# Streams and close finish times

Can a single [Feedback](FEEDBACK.md) reading distinguish two ways to
process the same stream? The client, [prices](model.json), inputs,
expected outputs and builds were fixed before these tests. Each program
generates its stream from compact arguments inside the measured process.
Generation and process startup count toward the time.

* [Cargoes](cargoes.py) finds the maximum total weight of concurrent
  bookings. A heap tracks active bookings. A sweep sorts starts and
  ends together. We varied the number of bookings (4,096, 16,384 or
  49,152), original order (sorted or shuffled) and maximum duration
  (8 or 8,192 ticks). The oracle accumulates changes by tick. Both
  methods have GCC C++20 and Rust 2024 builds.
* [Sensors](sensors.py) sums the peak smoothed level across frames.
  One loop processes a channel at a time. The other updates independent
  channels together at each step. We varied total readings (262,144,
  1,048,576 or 3,145,728), channels (4 or 32) and steps per frame
  (8 or 32). Weighted integer sums check the floating-point results
  exactly. Both methods have GCC and Clang C++20 builds.

## Comparing the first reading

Each problem contributed 48 executable and input pairs on one AMD EPYC
7B12 host. The [direct study](trial_replay.py) made 2,304 launches,
eight native and two per client on each of CPUs 0 and 2 per case.
Score the first native time and each client's first estimate against
the median of the seven later native times on that CPU.

The [worker study](trial_worker.py) instead uses the mean of the
two later native Aonohako runs per CPU at 256 ms. All cases finished
all six runs at that limit. The worker reading is the first native
run per CPU. Control and Feedback use the same direct estimates in
both studies. Neither client uses the problem, compiler or limit.

For order, both reference CPUs must agree on the faster method with
no tie. A clear gap requires a factor of at least 1.25 on both. Ratio
compares relative method times on all 48 pairs. Time compares absolute
times on all 96 cases. Each hit requires both readings to agree with
the direction or fall between 1/1.30 and 1.30 times the corresponding
reference.

| Reference | Reading | Order | Clear order | Ratio | Time |
| --- | --- | ---: | ---: | ---: | ---: |
| Direct | Native | 39/47 | 15/15 | 47/48 | 96/96 |
| Direct | Control | 35/47 | 15/15 | 25/48 | 55/96 |
| Direct | Feedback | 38/47 | 15/15 | 32/48 | 56/96 |
| Worker | Native | 29/38 | 10/10 | 44/48 | 90/96 |
| Worker | Control | 27/38 | 10/10 | 30/48 | 27/96 |
| Worker | Feedback | 29/38 | 10/10 | 31/48 | 28/96 |

Feedback also got the direction right on 80/80 clear direct changes
of size, layout, duration, channels or window. The largest of the
four estimates was within 1% of the smallest on 91/96 cases. The
worst spread was 1.0224×. Total instrumented CPU time was 31.60 s
for Feedback and 28.25 s for the control.

## A correct order can miss a deadline

The [worker protocol](TRIAL_LIMITS.md) made 4,608 native runs at
eight limits doubling from 2 to 256 ms. With three votes per CPU,
reserve the first on each CPU and require the four others to agree.
That leaves 754 of 768 case and limit combinations. In six pairs the
reference accepted exactly one method at one limit each. A hit
there requires both verdicts. Counts below are CPU 0 / CPU 2.

| Reading | Matches of 754 | Missed timeouts | False timeouts | Sole winner of 6 |
| --- | ---: | ---: | ---: | ---: |
| First worker | 751 / 749 | 2 / 4 | 1 / 1 | 4 / 4 |
| Control | 706 / 706 | 46 / 46 | 2 / 2 | 0 / 0 |
| Feedback | 703 / 703 | 50 / 50 | 1 / 1 | 0 / 0 |

Feedback ordered all six pairs correctly but let both methods finish.
For 16,384 ordered short bookings in GCC, the worker accepted the
heap and timed out the sweep at 4 ms. At 256 ms the later worker
means were 3.12 and 4.27 ms on CPU 0. Feedback estimated 2.39 and
2.87 ms. The [longer runs](SUSTAINED.md) cover larger gaps.

## Replay

From the Durante root these commands score recorded observations only.

```sh
python3 -B -m experiments.locality.trial_replay --sequences
python3 -B -m experiments.locality.trial_worker --sequences
python3 -B -m experiments.locality.trial_limits --sequences
```
