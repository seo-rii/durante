# Can a single saved address component recover scalar updates?

## Plan before timing the return interval and subset sum problems

The [compute experiment](COMPUTE_PAIRS.md) missed six timeouts in
both native recordings. On ballots the GCC and Rust builds compute
an address within the loop. GCC writes some fields in reverse order.
Other builds overwrite the pointer or index after their last store.
The next branch callback can no longer recover that address from
live registers alone.

The [candidate](https://github.com/seo-rii/durante/commit/95bb0dbffe78e366a10aced8a8d8793ee8d9a0cf)
accepts a reversed pair of adjacent fields and can save a single
address register before a store. It uses the existing branch
callback, distance bands, worker clock and prices. Keep both
clients fixed for the entire comparison. Neither is an installed
worker.

| Client | SHA-256 |
| --- | --- |
| With compute metadata | `4babfdc040d0fcf642ac0cef2829540c68ac1bb9796f136d77e5109da2a350d3` |
| With a saved register | `8b9f175d19bfcdee58f01142322e019583ce80ba358c7208483353fb9d829646` |

### Earlier inputs

All 73 earlier problems are development data. A pilot on ballots
and rectangle sums informed this experiment. Exclude its direct
runs. Repeat all 2,316 direct cases in both orders on CPUs 1 and 3
and compare 2,156 with their original worker votes. Separate the
first 71 problems and the two most recent ones. Reuse the original
[limits](JUDGE_GRID.md), [selected limits](WINDOWS.md) and the two
recordings on ballots and rectangle sums. Keep all regressions,
including those affecting a single input.

### Independent check

* [Return intervals](recency.py) totals the absolute changes in visit
  intervals for each object. Store the two latest visit times in
  records or in two arrays. Compare uniform visits with visits
  concentrated on a small subset of objects.
* [Subset sums](subsetweights.py) counts distinct reachable weights.
  Update single bytes or packed words in descending order. Use
  dense weights and multiples of 64. This tests sequential writes
  with and without word shifts.

Keep all 64 inputs, even for executables with no qualifying loop.
Check that all eight executables and sixteen input streams differ
from the previous 2,498 cases. Test four sizes and both input
distributions per method with GCC and Rust. Use the two CPUs and
the same [direct order](trial_saved_update.py) as for development.

Use native worker votes on CPUs 0 and 2 at 2, 4, 8, 16, 32, 64, 128
and 256 ms. Repeat the **entire** native grid once, including the
controls. Compare both recordings and require all eight votes on
the same input to confirm a timeout across recordings. All inputs
must pass unanimously for a submission to pass. Keep mixed votes
separate. Estimate each input from one normal run with the same
parameters for every problem.

Report corrections and regressions at both input and submission
level, timing error factors, method order, metering CPU time and
the results of the first measurement on each CPU. The native
worker remains the reference. Do not change the sampler or clock
on the strength of these results.

## Results

**Keep native judging enabled.** The client that saves a register
fixed five submission verdicts on ballots, a problem we used to
design the change. It left settled verdicts on the other 74
problems unchanged. On the two new problems, all clients still
missed five timeouts. This comparison measures the combined effect
of saving a register and accepting reversed fields.

The two new problems completed before a host restart. We discarded
the unfinished comparisons on earlier problems and ran all 2,316
cases again on both CPUs. We verified the input files, executables,
runtime and client digests against the original registrations.
Both clients ran together in each comparison. The native worker
votes and installed measurements were unchanged. Compare metering
costs within paired runs because host load varied.

Use the [original voting rule](JUDGE_GRID.md#original-limits).
The first native run on each CPU is a baseline. The next two runs
on each CPU decide each input. A submission is a build at a given
limit. Use the largest estimate across its inputs for each pass
and count equality with the limit as a pass. Count a stable error
when **all four** predictions disagree with the settled verdict.
Every prediction uses one ordinary run. The repeats measure
agreement and never enter the prediction as an average.

The original comparison uses 106,560 native launches and 8,880
installed reports across 2,220 inputs with a build. The two repeat
grids add 3,072 native launches each. Keep them out of the original
denominators. When pooling recordings, require all eight votes
on the **same** input to establish a timeout.

### Original limits across 75 problems

The three columns of errors count settled submission limits.
The 73 development problems include the earlier 71. Only return
intervals and subset sums were new to this experiment.

| Problems | Settled | Mixed | Installed | With compute metadata | With a saved register |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier 71 | 2,186 | 86 | 94 | 72 | 72 |
| All 73 development | 2,248 | 88 | 101 | 79 | 74 |
| Two new | 64 | 0 | 5 | 5 | 5 |
| All 75 | 2,312 | 88 | 106 | 84 | 79 |

All four passes of each client agreed on every settled submission.
The first native runs on CPUs 0 and 2 made 18 and 24 errors.
Compared with the installed worker, the saved register client
corrected 27 missed timeouts and introduced no submission errors.
Its remaining 79 errors affected 45 problems.

| Estimate | Missed timeouts | False timeouts | Inputs within 1.30× of native | Median factor | p95 factor | Correct method orders |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Installed | 96 | 10 | 1,617 / 2,220 | 1.154 | 1.921 | 547 / 559 |
| With compute metadata | 74 | 10 | 1,657 / 2,220 | 1.149 | 1.783 | 548 / 559 |
| With a saved register | 69 | 10 | 1,670 / 2,220 | 1.147 | 1.751 | 550 / 559 |

Use the worse of the two first timing factors and require correct
method order on both CPUs, as in the [installed comparison](JUDGE_GRID.md#original-limits).
Of 896 native submission timeouts, the saved register client
predicted 827. Every one of those predictions included at least
one input with four native timeouts. The compute client predicted
822. On its first pass on CPU 1 it got GCC Cartesian drift right
at 16 ms only because the local input crossed the limit. The local
votes were mixed. Only the random input timed out unanimously.

Even after seeing all settled decisions, a common multiplier of
the saved register estimate leaves at least 64 errors. Any common
nondecreasing conversion leaves at least 49. The [bound](trial_deadline_conflicts.py)
credits a submission if even one prediction is correct. Doubling
each first estimate still missed GCC diagonal drift and Rust
columns on return intervals at 16 ms on both CPUs.

### Errors on individual inputs

Of 17,760 input limits, 513 had mixed native votes. A split
prediction below means the client made both predictions across
its four passes on a settled input. Installed measurements used
CPUs 0 and 2. The direct clients used CPUs 1 and 3.

| Estimate | Stable errors | Split predictions | Errors on first pass per CPU |
| --- | ---: | ---: | ---: |
| Installed | 387 | 2 | 388 and 387 |
| With compute metadata | 326 | 5 | 330 and 328 |
| With a saved register | 316 | 3 | 317 and 318 |

On the earlier 71 problems there were no unanimous reversals
between the two direct clients. Stable errors nevertheless rose
from 282 to 283. For GCC batched sensors at 8 ms, three compute
predictions missed a timeout and one exceeded the limit by 58 ns.
All four saved register predictions missed it. Rerunning the same
compute client as in the [previous study](COMPUTE_PAIRS.md#results)
also changed at least one prediction at six input limits across
the 73 problems. It changed no settled submission predictions.

Against the installed worker, the saved register client corrected
82 input limits on all four passes and introduced 11 false
timeouts. These were four on credits, three on rainfall, two on
key layout and one each on ballots and drift. Against the compute
client, all 12 unanimous corrections and the one unanimous
regression were on ballots. Changes involving split predictions
stay separate from these counts.

On the [repeated selection of eleven large misses](JUDGE_GRID.md#original-71-problems),
nine timeouts survived both recordings. Both experimental clients
still missed four of them, on Rust breadth-first branch layout,
Rust weighted credits, GCC diagonal drift and Rust trie prefixes.
At the separate [selected limits](WINDOWS.md), both experimental
clients made 67 errors on the 83 settled targets, versus 69
installed. This selection deliberately concentrates errors.

### Ballots and rectangle sums

The saved register corrected five of the six missed submission
timeouts that survived both native recordings. All five were on
ballots. The remaining miss was the Rust counts build at 16 ms.
On the scattered input with 1,048,576 entries, native controls in
the first recording averaged 26.57 ms. All four estimates stayed
below 15.38 ms.

| Native votes per input | Settled submissions | Errors before | Errors after | Input limits corrected | New input errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original four | 62 / 64 | 7 | 2 | 12 | 1 |
| Second four | 60 / 64 | 7 | 1 | 14 | 1 |
| All eight | 59 / 64 | 6 | 1 | 12 | 1 |

The new input error persisted in both recordings. For GCC margin
with 1,048,576 sequential entries the estimate rose from 5.67 to
8.66 ms and crossed the 8 ms limit. The same build also had a
scattered input that timed out in all eight native votes. Correctly
predicting that timeout fixed the submission even though the
sequential input now failed in simulation. No submission regressed.

On the first recording, 54 of 64 estimates fell within a factor
of 1.30 on both CPUs, up from 42. Thirteen ballot inputs moved
inside that range. The sequential input above moved outside it.
The 95th percentile error factor fell from 3.066 to 1.367.
The number of correctly ordered methods rose from 17 to 19 of 21
clear pairs.

### Two new problems

**Keep native judging enabled.** All three clients missed the same
five timeouts on return intervals. These were the two GCC builds
at 16 ms, Rust columns at 8 and 16 ms and Rust records at 16 ms.
Each failure included an input with eight native timeouts across
both recordings. All four estimates passed in each case. No
submission on subset sums was misjudged.

| Native votes per input | Settled submissions | Missed timeouts | False timeouts | Wrong input limits / settled |
| --- | ---: | ---: | ---: | ---: |
| Original four | 64 / 64 | 5 | 0 | 22 / 496 |
| Second four | 64 / 64 | 5 | 0 | 25 / 501 |
| All eight | 64 / 64 | 5 | 0 | 22 / 490 |

Each first prediction gave the same error counts as all four
predictions. The first native runs on CPUs 0 and 2 made zero and
two submission errors against the original votes. Both made zero
against the second votes. The second recording repeated all
3,072 native launches. The median ratio of second to first mean
control time was 0.992. For 62 of 64 inputs the two means agreed
within a factor of 1.30.

| Estimate | Return intervals within 1.30× | Subset sums within 1.30× | Median factor | p95 factor |
| --- | ---: | ---: | ---: | ---: |
| Installed | 9 / 32 | 28 / 32 | 1.170 | 2.309 |
| With compute metadata | 9 / 32 | 27 / 32 | 1.168 | 2.285 |
| With a saved register | 9 / 32 | 27 / 32 | 1.169 | 2.291 |

The last two columns cover all 64 inputs. Compare the first estimate
on each CPU with the mean of the four held-out native controls in
the original recording. Keep the larger error factor. Select the
original recording in the viewer to reproduce these factors.
The pooled view uses all eight controls. All three clients
ordered all 12 clear method pairs correctly. The largest error
with a saved register was a factor of 2.77 on Rust columns with
524,288 objects and uniformly distributed visits. The native
controls averaged 20.80 ms and both first estimates were below
7.6 ms.

In a [follow-up on these same two problems](TESTED_READS.md#results),
we observed pairs of reads before a zero test. Two submission
predictions changed to the correct verdict. Only one identified a
confirmed late input. In the other, a different input with mixed
native votes crossed the simulated limit.

### Metering cost

The two direct clients ran on 2,380 inputs, including 160 without
eligible worker references. The 25,696 launches consisted of
19,040 metered runs and 6,656 native controls. The following CPU
times sum the metered runs only.

| CPU | With compute metadata | With a saved register | Change |
| --- | ---: | ---: | ---: |
| 1 | 509.429 s | 508.482 s | −0.19% |
| 3 | 495.159 s | 493.692 s | −0.30% |
| Both | 1,004.588 s | 1,002.173 s | −0.24% |

The saved register client used less CPU on 46 of the 78 problems
in the direct comparison. The median change per problem was −0.38%.
Resampling whole problems 10,000 times with replacement (seed 77)
keeps both CPUs, all builds and all passes of each problem together.
The 2.5th and 97.5th percentiles of the change in total CPU time
were −0.82% and +0.33%. This does not establish a speedup.

On just the 2,220 inputs with worker references, metered CPU time
went from 949.676 to 947.415 seconds. The installed worker used
940.782 seconds in a separate campaign. Its [6.15× cost relative
to native controls](JUDGE_GRID.md#all-75-problems) remains a
constraint on replacing native judging.

## Replay

Run these commands from the repository root. They use the archived
measurements. The report keeps the two sets of worker votes separate
and also shows the decisions supported by both recordings. The HTML
viewer works offline. Select **전체 75개** for the original limits
across the whole suite. The two smaller groups also offer the
second recording and pooled votes. Choose the recording, build,
input, deadline and measurement pass to inspect votes or download a CSV
of the matching rows. For a native submission timeout, the detail
view gives the number of predictions that exceeded the limit on
at least one confirmed late input. The JSON field `timeout_inputs`
also separates predictions triggered by mixed votes from those
triggered exclusively by inputs that passed unanimously.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_saved_update \
    experiments.locality.test_trial_saved_score experiments.locality.test_trial_compute_repeat \
    experiments.locality.test_trial_counters experiments.locality.test_operand_view
python3 -B -m experiments.locality.trial_saved_score > saved.json
python3 -B -m experiments.locality.operand_view --saved > saved.html
python3 -B -m experiments.locality.trial_counters row-saved > saved-counters.jsonl
```

For fresh measurements use new output paths. Follow the
[worker setup](V15R1.md#reproduce-the-installation-and-schedules).
Set `AONOHAKO` to a checkout of the [capture server source](https://github.com/seo-rii/aonohako/tree/588393980f84a4fed7bb8b47919de13c00056395)
and use Go 1.26.11. The [later change to cgroup CPU accounting](https://github.com/seo-rii/aonohako/pull/346)
changes the server digest. The registered runs used the embedded
development helper without a separate cgroup per execution.
Keep the server digest check in place when reproducing them.
The worker requests for the two new problems are identical in both
native recordings and the installed comparison.

```sh
python3 -B -m experiments.locality.trial_v15r1 --group reuse --prepare reuse.jsonl.gz
for cpu in 0 2
do
  for phase in first installed repeat
  do
    kind=--v15r1-reuse-native
    if [ "$phase" = installed ]; then kind=--v15r1-reuse; fi
    taskset -c "$cpu" bash experiments/locality/capture_long.sh \
      "$AONOHAKO" "$INSTALL" "$IMAGE" "$cpu" "reuse-$phase-cpu$cpu" "$kind" reuse.jsonl.gz
  done
done
```

For the direct comparison set `DRRUN` to the pinned v15r1 runner
and `COMPUTE` and `SAVED` to the two client paths of equal length
after resolving symlinks. Use the other keys in
`trial_saved_update.PANELS` to measure the earlier inputs.

```sh
for cpu in 1 3
do
  taskset -c "$cpu" python3 -B -m experiments.locality.trial_saved_update \
    --cohort reuse --cpu "$cpu" --drrun "$DRRUN" --base "$COMPUTE" --plus "$SAVED" \
    --capture "saved-update-reuse-cpu$cpu.json.gz"
done
```
