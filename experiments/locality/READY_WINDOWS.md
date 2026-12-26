# How much can the original deadlines hide?

## Plan before the intermediate native runs

The [two neighbor and tile problems](TESTED_PAIRS.md) and the
[two placement and sum problems](GATHER_STORE.md) each used powers
of two. Agreement at 16 and 32 ms leaves open how a submission would
behave between those limits. We chose this check after seeing both
sets of measurements. Treat all four problems as development data
here. Keep the two groups separate, with their original results intact.

Use 12, 20, 24 and 28 ms for **every** build and input. Reuse the
original 256 ms requests to measure drift only. Do not include
these controls in the four-deadline accuracy scores. Keep the same
16 executables and 128 cases. Use the same four previously recorded
estimates per client. Do not refit prices, select a client per problem,
interpolate native results or change the clocks of individual cases.

Run the [registered packets](trial_ready_windows.py) through the
[target-ready server](TARGET_READY.md) twice on CPUs 0 and 2. Each
round includes three native votes per CPU at each deadline. Keep the
first vote per CPU as a baseline and hold out the other two as the
reference. This gives 7,680 launches, including 1,536 controls.
Require distinct receipts and verify request, executable, answer,
server, CPU and run order before scoring.

Report the first, second and pooled references for each group. At
each limit a submission passes only if all reference votes pass on
all eight inputs. A timeout needs unanimous timeouts on at least one
input. Leave the remaining decisions mixed. Count wrong submission
and input decisions, distinguish false from missed timeouts and
check whether predicted late inputs were actually late. Compare the
unchanged installed worker to the paired direct clients with and
without the extra lookup. These runs cannot certify either client for
judging.

## Results on the four new limits

**The earlier grid hid missed timeouts.** For permutation placement
and maximum sums, both direct clients had zero errors among 60 settled
submission limits on the earlier grid. Both missed seven among 29 at
the intermediate limits. All seven were on placement. At 24 ms,
the unchanged GCC fused estimate of 21.81–21.84 ms missed a timeout
on the largest random input. Rust missed both methods at 20, 24
and 28 ms.

This is a stress test. The two groups had only **one** settled passing
submission between them. These rates cannot estimate ordinary judging
accuracy or show that the clients avoid false timeouts. On individual
inputs the lookup client did predict five false timeouts in the second
group. Keep the original results and the intermediate results separate.

### How often did the predictions disagree?

Each row starts from 32 submission limits and 256 input limits.
Settled counts exclude mixed native votes. Errors count decisions
wrong on all four estimates in installed / two-load / lookup order.
The estimates agreed across their four runs on every settled decision.
All submission mistakes were missed timeouts.

| Group | Recording | Settled submissions | Submission errors | Settled inputs | Input errors |
| --- | --- | ---: | ---: | ---: | ---: |
| Neighbors and squares | First | 31 | 17 / 17 / 11 | 244 | 22 / 22 / 14 |
| Neighbors and squares | Repeat | 31 | 17 / 17 / 12 | 246 | 22 / 22 / 15 |
| Neighbors and squares | Pooled | 30 | 16 / 16 / 11 | 239 | 20 / 20 / 13 |
| Placement and sums | First | 29 | 9 / 7 / 7 | 252 | 25 / 23 / 23 |
| Placement and sums | Repeat | 32 | 12 / 10 / 10 | 245 | 22 / 20 / 20 |
| Placement and sums | Pooled | 29 | 9 / 7 / 7 | 235 | 14 / 12 / 12 |

The lookup identified a confirmed late input in 18 of 29 pooled
timeouts on neighbors and squares, up from 13. It still missed
seven on deletion and four on square counting. On placement and
sums both direct clients identified a confirmed late input in 22
of 29. The installed client did so in 20. None of these correct
timeout predictions depended solely on inputs with mixed votes.

All five lookup corrections came from GCC deletion. Both methods
improved at 12 and 20 ms, and the record layout also improved at
24 ms. On the placement group, the two-load client had already
recovered two installed misses at 20 ms.

| Deadline | Neighbors and squares, mixed | Errors | Placement and sums, mixed | Errors |
| --- | ---: | ---: | ---: | ---: |
| 12 ms | 0 | 2 / 2 / 0 | 0 | 0 / 0 / 0 |
| 20 ms | 0 | 5 / 5 / 3 | 0 | 4 / 2 / 2 |
| 24 ms | 1 | 5 / 5 / 4 | 1 | 3 / 3 / 3 |
| 28 ms | 1 | 4 / 4 / 4 | 2 | 2 / 2 / 2 |

Each column group contains eight submissions per limit before
excluding mixed votes. Only GCC rolling squares passed, at 28 ms.

### Native repeatability

The first native vote on each CPU agreed with every settled pooled
submission decision. Across the two groups the first vote on CPU 0
incorrectly timed out on one settled input. CPU 2 had no such error.
The server reported `wait_rusage` for all 7,680 new runs. The replay
checks 20,480 distinct response hashes including the earlier 12,800
records from these groups.

All 1,536 controls finished within 256 ms. Divide the mean of four
held-out control times per input by the corresponding mean in the
earlier recording. The median ratios on neighbors and squares were
1.056 and 1.040 in the first and second rounds. On placement and sums
they were 0.937 and 0.992. Comparing the second new round directly
to the first gave 0.991 and 1.026 respectively. The controls show
how timing changed on this shared host. The comparison cannot isolate
the effect of spacing the deadlines more closely.

### Replay

These commands read the archived requests and responses from the
Durante root.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_ready_windows \
  experiments.locality.test_trial_ready_window_results
python3 -B -m experiments.locality.trial_ready_window_results > ready-results.json
```

For new measurements, use the [target-ready source, runtime and
image](TARGET_READY.md#reproduce-the-comparison) and fresh output paths.
The launcher checks the server binary against the registered digest
before starting the worker.

```sh
python3 -B -m experiments.locality.trial_ready_windows --prepare ready.jsonl.gz
for cpu in 0 2
do
  for phase in first repeat
  do
    taskset -c "$cpu" bash experiments/locality/capture_long.sh \
      "$AONOHAKO" "$INSTALL" "$IMAGE" "$cpu" "windows-$phase-cpu$cpu" --ready-windows ready.jsonl.gz
  done
done
```
