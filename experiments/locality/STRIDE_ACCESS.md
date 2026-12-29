# Does tracking the input address correct more native timeouts?

**Keep native judging enabled.** The byte cursor client corrected 22
additional submission limits on the target-ready worker. It still
missed 74 timeouts and cost 0.78% more CPU time than the preceding
client. Both use the same conversion from counters to worker time
on every input.

## The change

Two unsigned bounds checks can split a dependent read across three
basic blocks. A compiler can advance a byte offset by four in place of
increasing an element index by one. Either register in an unscaled
sum can be the offset. The [byte cursor client](https://github.com/seo-rii/durante/commit/3c1b2cc7e7e308826e755510063aa62270a11571)
requires the other address component and the table base to remain
fixed. It checks the actual successor and the step across the back
edge. Both the table lookup and the final access must still address
four-byte words. A result that overwrites the cursor cannot establish
the step even when its value happens to match.

The final access can be a load, a counter update or a store. Only the
ordinary sample of the second read can add a delay. A shared marker
must recover the existing feedback, update or reduction description
exactly. The [instruction replay](https://github.com/seo-rii/durante/blob/3c1b2cc7e7e308826e755510063aa62270a11571/tests/test_client_replay.py)
checks both address orders, wrong strides, changes to the table,
loss of the back edge and conflicts with earlier measurements.
The sampling period, counter format, live clock and prices stay fixed.

## Protocol

Compare the [final access client](TERMINAL_ACCESS.md) with the byte
cursor client directly on CPUs 4 and 6. Alternate ABBA and BAAB and
reverse both case order and arm order on the other CPU. Use live
accounting, ASLR, equal-length client paths, the v15r1 engine with
the [runtime backport](PR_RUNTIME.md) and the frozen worker clock.
The installed comparison comes from worker responses on CPUs 0 and 2.
Each response identifies its server, request and complete event stream.
The two workers have separate native references.

| Source | Problems with votes | Direct cases | Binaries | Runs per client | Native controls |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Historical schedules](trial_stride_history.py) | 75 | 2,380 | 312 | 9,520 | 6,656 |
| [Target-ready schedules](trial_stride_pairs.py) | 14 | 448 | 56 | 1,792 | 7,168 |

For a submission at a given limit, a timeout on any input with
unanimous held-out votes decides the submission. A pass requires
unanimous passes on every input. The remaining verdicts are mixed.
Count a stable error when all four predictions disagree with a
settled verdict. Align executions across a build's inputs before
taking the maximum. A split prediction remains visible in the
viewer. The intermediate limits deliberately probe the error region,
so these error rates describe this experiment.

## Original worker

The byte cursor change left all **2,312 settled submission verdicts**
unchanged. Each input limit also kept its classification as correct,
missed, false, split or mixed. These figures use 8,880 worker reports
and 106,560 native runs for 75 problems. There were 88 mixed
submissions and 513 mixed input limits.

| Stable errors | Missed timeouts | False timeouts | Total |
| --- | ---: | ---: | ---: |
| Installed worker | 96 | 10 | 106 |
| Final access | 64 | 10 | 74 |
| Byte cursor | 64 | 10 | 74 |

Of 17,247 settled input limits the byte cursor client missed 162
timeouts, added 143 and split on two. On 1,677 of 2,220 inputs the
first prediction on each CPU was within a factor of 1.30 of the
native mean, down from 1,679 with final access. The median worst-of-two
factor was 1.147, the 95th percentile 1.721 and the maximum 6.828
on `drift/gcc-diagonal/1048576/random`.

The direct schedules also contain 160 inputs from three problems
without matching worker votes. Across all 2,380 cases the clients
used 1,092.630 and 1,094.070 CPU seconds. The change was +0.13%
with a 95% interval of −0.22% to +0.48% across 10,000 whole-problem
resamples. On the 416 cases with matched native controls the cost
went from 7.16× to 7.20× native. On the 107 cases averaging at
most 4 ms it reached 32.08×.

## Target-ready worker

Use 71,680 responses. Keep the last two of three native runs on each
worker CPU in each of two rounds, giving eight votes per input and
deadline. The original limits are the eight powers of two from 2
through 256 ms. The [intermediate limits](trial_depot_windows.py) are
12, 20, 24 and 28 ms. The extra 256 ms control in that recording
contributes no additional verdict. All responses used `wait_rusage`.
These measurements cannot validate the target-ready cgroup timer.

| Submission limits | Settled | Mixed | Installed | Final access | Byte cursor |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original eight | 410 | 38 | 41 | 27 | 22 |
| Intermediate four | 219 | 5 | 106 | 69 | 52 |
| Both grids | 629 | 43 | 147 | 96 | 74 |
| First twelve problems | 535 | 41 | 123 | 79 | 61 |
| Two new problems | 94 | 2 | 24 | 17 | 13 |

Every error in the table was a missed timeout. Each of the 22
corrections over the previous client had at least one input with
eight native timeouts and four late predictions. No settled submission
regressed. Five Rust builds each corrected four limits, on `batchjoin`,
`bucketpairs`, `depotload`, `pricebook` and `twostep`. The fused
`rerouting` build corrected the other two.

The [new schedules](trial_depot_zone.py) contain eight binaries
and 16 inputs distinct from all 2,946 earlier cases. In
[depot load balancing](depotload.py) the direct Rust build corrected
20, 24, 28 and 32 ms. Its largest global input was late at all four
limits. All eight misses on [zone crossings](zonecut.py) remained.
Later experiments informed by these results must treat both problems
as development data.

Of 5,376 individual input limits, 354 had mixed native votes.
The byte cursor client missed 165 timeouts and added eight false
timeouts on the other 5,022. No input regressed against the preceding
client. The two 2 ms misses relative to the installed worker,
`solidtiles/gcc-rolling/128/runs` and `unlinking/gcc-records/4096/local`,
also occurred in the [direct installed comparison](ONE_CLIENT.md#twelve-problems-on-the-target-ready-worker).

For each input, take the larger multiplicative error of the two
first predictions, one per CPU, against the original native mean.
The largest remaining factor is on `recentids/gcc-mapped/2097152/uniform`.

| Client | Median | 95th percentile | Worst | Within a factor of 1.30 |
| --- | ---: | ---: | ---: | ---: |
| Installed worker | 1.254 | 3.123 | 11.710 | 253 / 448 |
| Final access | 1.216 | 2.417 | 5.412 | 287 / 448 |
| Byte cursor | 1.191 | 2.301 | 4.999 | 304 / 448 |

Metering these 448 inputs four times took 155.287 and 156.505
CPU seconds for the two direct clients. The increase was 0.78%
with a 95% interval from +0.28% to +1.39% across 10,000 whole-problem
resamples. Relative to the matched native controls, the cost rose
from 7.64× to 7.70×. Even the new client cost 31.03× on the 221
cases averaging at most 4 ms natively.

## Can one conversion fit both workers?

Give the conversion every settled verdict in advance. Favor one
worker first and minimize errors on the other among tied solutions.
Count a stable error only if all four predictions are wrong. Each
cell shows errors on the original 75 problems followed by errors on
the 14 target-ready problems. The populations keep their own votes.

| Conversion of the byte cursor estimate | Original first | Target-ready first |
| --- | ---: | ---: |
| Frozen | 74 / 74 | 74 / 74 |
| One multiplier | 60 / 42 | 130 / 20 |
| Any nondecreasing function | 45 / 17 | 84 / 8 |

No single multiplier attains both individual minima. Even allowing
an arbitrary nondecreasing function cannot reconcile a native pass
on `xornearest/gcc-sweep` with a native timeout on
`ancestors/gcc-lift` at 16 ms. The smallest peak for the pass was
14.073190 ms and the largest for the timeout was 13.128180 ms.
Requiring every native pass to pass on all four predictions forces
at least one wrong prediction on 106 historical timeouts and 54
target-ready timeouts. These bounds describe the measured client and
deadlines. Changing the underlying counters can change the ordering.

The [common viewer](uniform_view.py) checks the multiplier breakpoints
as exact fractions and computes the monotone bound over all deadlines.
The slider exposes integer percentages for inspection. A value on
the slider need not attain the exact optimum.

An independent [counter comparison](trial_counter_limits.py) allows
an arbitrary time for every distinct complete counter vector. In
68,988 settled historical observations, the byte cursor client still
forces four errors. Two different vectors each had both native
outcomes on `fractions/clang-divide/1440` at 4 ms. The pooled
remeasurement of the conflicting cases forces zero errors, as does
the target-ready set. These figures count individual observations
and only bound what could be recovered from this particular recording.

## Reproduction

Run from the study checkout. The [local launcher](TRIAL_RUN.md)
also accepts the byte cursor library with the pinned v15r1 runtime.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_stride_results
python3 -B -m experiments.locality.trial_stride_results --history
python3 -B -m experiments.locality.trial_stride_results --history-cost
python3 -B -m experiments.locality.trial_counter_limits --stride
python3 -B -m experiments.locality.trial_counters row-stride > recent.jsonl
python3 -B -m experiments.locality.trial_counters row-stride-history > history.jsonl
python3 -B -m experiments.locality.uniform_view --stride > common.html
for group in history original windows depot-zone depot-zone-windows
do
    python3 -B -m experiments.locality.operand_view --stride "$group" > "$group.html"
done
```

The two JSONL exports contain 3,584 and 19,040 counter vectors.
Both clocks are recomputed from each vector. Native durations
remain outside the exported counters. Open the HTML pages locally
to inspect the inputs or to vary one multiplier across both workers.
