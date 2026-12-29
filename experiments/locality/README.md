# Native CPU estimates from a single ordinary Durante run

For a local run, see the [measurement command](TRIAL_RUN.md), the
[Dispatch client](DISPATCH.md) and the [worker projection](PROJECTION.md).
The [runtime backport](PR_RUNTIME.md) documents the distinct installation
identities of the v14r1, v15 and v15r1 workers.
Both the live command and the saved-report command give a second time
under `worker_projection`. It uses the same counters and one set of
coefficients for all programs. A saved result with a supported output
check and a limit also carries a simulated verdict for each clock.

**Keep native judging enabled.** With one [byte cursor client](STRIDE_ACCESS.md)
and the same prices on both workers, stable submission errors fell
from 106 to 74 among 2,312 settled historical limits and from 147
to 74 among 629 on the newer worker, relative to the installed
reports. The latter 74 were all missed timeouts. The experiment used
7.20× and 7.70× native CPU time on the two sets of matched controls.
The workers use different problems and deadlines.

The [earlier comparison](ONE_CLIENT.md#results) included twelve newer
problems. The current one adds depot load balancing and zone crossings.
For local comparisons of four builds, [sharing the launcher](ELF_COST.md)
saved 46.1% of total command CPU with one input and 12.7% with eight.

[Compare one multiplier on both](STRIDE_ACCESS.md#can-one-conversion-fit-both-workers)
with the offline viewer. Run this from the study checkout and open
`common.html` locally.

```sh
PYTHONPATH="$PWD:$PWD/tests" python3 -B -m experiments.locality.uniform_view --stride > common.html
```

In the [75-problem worker comparison](JUDGE_GRID.md#all-75-problems)
the installed v15r1 worker estimate got 2,206 of 2,312 settled
submission limits right. It missed 96 timeouts and added ten.
On the 20 problems added after fitting the clock it missed 58
timeouts and added three among 614 settled decisions. Metering
the full set used 6.15 times the native CPU time. A common
nondecreasing conversion of this estimate would still leave at
least 66 submission errors.

On [three additional problems](CHANGE_PRESSURE.md)
the default v15r1 clock missed seven timeouts on 93 settled
submission limits. A fixed correction for nonperiodic branch changes
recovered one. Among 110 suspected errors at
[previously untested limits](WINDOWS.md), **69** recurred across
two native runs on 38 problems. The selection deliberately sought
disagreements. Its error fraction does not represent ordinary
submissions. [Build an offline viewer](WINDOWS.md#replaying-both-runs)
to compare both runs, switch clocks and inspect each vote.

Changing the conversion of an existing estimate has limits.
[Contradictory decisions](WINDOWS.md#can-one-conversion-fix-the-errors)
force at least 36 errors under any common nondecreasing conversion
of the installed estimate on the original 61 problems.
In the [key layout experiment](KEYSLOTS.md#same-report-different-verdict),
two inputs produced eight identical full reports but opposite native
verdicts at 16 ms. A [second recording](REPORT_LIMITS.md#which-disagreements-repeated)
confirmed both decisions across all eight native votes per input.
Even a new formula using every reported field
would have to give both inputs the same verdict. A [motion sample
at the next branch](PAIRED_UPDATES.md#results) distinguished these
inputs. It missed all nine of the same submission timeouts on
two further problems. Including [integer memory operands](INTEGER_OPERANDS.md#results)
fixed six of those nine but missed the same eight timeouts as the
installed client on two new problems. [Keeping the compute cost
alongside the read count](COMPUTE_PAIRS.md#results) fixed four more
submission errors across the earlier 71 problems, leaving 72.
On ballots and rectangle sums all three clients missed the same
six timeouts among 59 decisions settled across two recordings.

The [saved register experiment](SAVED_UPDATES.md#results) recovered
five of the six ballot timeouts. Across all 75 problems, the
experimental submission error count fell from 84 to 79 out of
2,312 settled limits. All five gains came on a problem used to
design the change. Metering CPU time changed by −0.24%, with a
[resampling interval](SAVED_UPDATES.md#metering-cost) spanning zero.
On two new problems the installed worker and both experimental
clients missed the same five timeouts among 64 submission limits.
A [diagnostic on paired reads](TESTED_READS.md#results) then
corrected two submissions but only one of those corrections
identified a confirmed late input.

On the [target-ready worker build](TARGET_READY.md), all four
installed predictions stayed on the same side of every submission
limit for return intervals and subset sums. Four native verdicts
became mixed. That explains why one of the five misses drops out
of the new comparison. Keep the two builds separate.

On [neighbor deletion and square counting](TESTED_PAIRS.md#independent-results),
the two-load client and its predecessor both missed the same four
submission timeouts as the installed client among 61 settled limits.
The estimate for deleting a million points in random order was
as much as 3.26× too low. The two problems used the target-ready
server and stay outside the original 75-problem totals.

[Sampling an indexed load before a store](GATHER_STORE.md) recovered
two of those four timeouts on confirmed late inputs. On permutation
placement and maximum sums both direct clients then got all 60
settled submission limits right. [Checking between the powers of
two](READY_WINDOWS.md) exposed seven missed placement timeouts in
29 more settled submission limits. Every one of those 29 timed out.
On deletion and square counting, the lookup missed 11 of 30 at
the extra limits. These follow-up grids deliberately probe the gap
between the original limits. They do not estimate population accuracy.

[Following the stream index](INDEXED_STREAM.md) recovered four
submission timeouts on a new C++ program. [Following bounds checks](CHECKED_GATHER.md)
then helped a Rust program in development but changed no decision
on the next pair of problems. [Recovering reloaded array bases](RELOADED_GATHER.md)
showed the same pattern. Five corrected development limits shared
one Rust input. No decision changed on batch joins or pair counting.
Both direct clients still missed 19 of 32 submission limits on
the intermediate grid for those two problems.

The [same client across ten problems](READY_CLIENTS.md)
reduced submission errors from 102 to 70 among 447 settled
limits on the two grids. [Tracking a final read or counter
update](TERMINAL_ACCESS.md#results) recovered eight more on those
problems. On two new problems that rule fixed four of 21 misses
among 88 settled limits. All four were on the same GCC price
lookup. It missed the same eight timeouts on parcel balances.
Metered CPU time increased 1.24% relative to the previous
experimental client on the twelve problems.
For the [original 75 problems](CLIENT_HISTORY.md), keep the
worker and direct baselines separate. A change can fix a
submission without finding the input that actually timed out.

For measurement speed, [separate the cost of launching the engine,
collecting counters and maintaining the clock](LAUNCH_COST.md).
On 64 cases, the live clock added 2.6 ms per run on average.
Launching and running under the engine and client already cost
101.7 ms above native execution. [Nine changes to block entries
and translation](ENTRY_COST.md) failed to show repeatable savings.

The [offline comparison](SAVED_UPDATES.md#replay) shows votes and
timings on 75 problems. Check the individual inputs behind a
submission timeout and switch between the original and repeated
votes on four problems. See also the [branch cost](WINDOW_SPEED.md)
and [compiler, block scan and callback comparisons](TRANSLATION_SPEED.md).

For **local Aonohako grading**, start with the
[installed v15r1 comparison](V15R1.md). It uses the Dispatch sampler
and the same prices and conversion as [installed v15](PROJECTION.md#what-the-installed-worker-can-predict).
The two installations are scored against the same native runs. With
whole batches held out, v15r1 reproduced the exact set of passing
builds in 51 of 71 split decisions across 55 problems. The earlier v15
matched 29. First native runs matched 68 and 64 on the two CPUs. On
[three problems excluded from calibration](UNSEEN.md), v15r1 placed
65 of 72 timings within a factor of 1.30 on both CPUs. It missed eight
timeouts and predicted four extra ones on each CPU out of 562 settled
decisions. The first native runs made four and five errors. Changing
the [native reference](PR_RUNTIME.md#results-on-the-72-cases) changes
the comparison. Keep the native verdict for grading.

On [three more problems](PROSPECTIVE.md), the public worker clock
matched **549 of 558** settled decisions per CPU. The
[sparse memory correction](SPARSE.md) made the same nine errors.
Both clocks placed 58 of 72 timings within 1.30× on both CPUs.
The largest error persisted on two additional CPUs. A Rust graph
search took over 30 ms against a prediction near 13 ms.

For the largest remaining v15r1 error, the [copied row experiment](ROWS.md)
compares two direct clients on 61 problems. Recognizing a register
copy restores the order of the Rust trie's narrow and wide inputs.
Both clients still miss the 64 ms timeout. The worker installation
remains unchanged.

The [row scan experiments](CADENCE.md) compare two ways to detect
sequential scans across interleaved memory regions. The second rule
corrected two timeout predictions on the wide tries, with no other
settled deadline changes on either CPU. The remaining errors include
the Rust trie's 64 ms limit and a compiled state machine where the
client missed the dependency between reads.

The [table and tree experiments](ROW_DEPENDENCIES.md) follow the value
that selects the next row. On the same 61 problems the original
client got 13,794 of 14,014 input decisions right on each CPU.
The final client got 13,796 right. Across 1,886 settled submission
limits it still missed 46 timeouts and predicted nine extra ones
on all four runs. Measuring the full schedule cost 1.07% more CPU
time.

On 108 additional compiled cases the number within 1.30× of the
local native time rose from 40 to 47. The same comparison on
98 assembly cases went from 37 to 61.
These inputs helped develop the client. On the subsequent
[nearest XOR problem](XORNEAREST.md), both direct clients missed
five of 184 settled deadlines on each CPU. Both missed the 32 ms
timeout on the large Rust trie.

The [block entry comparison](ENTRY.md) tested a shorter counter
sequence on 64 problems. Both direct clients produced the same first
decisions on 14,014 settled worker deadlines per CPU. Total CPU time
rose by 0.21%, so the proposed change remains an experimental patch.

These commands create standalone Korean viewers from the local
archives. The first two compare both clocks on the same first worker
report. The third does this for the direct Dispatch client. The
fourth applies the same worker clock to two direct clients. The
fifth compares the public and sparse conversions on the same reports,
starting with the three new problems. The last shows each step of
the row experiments with both repetitions, native references, deadline
filters and separate CSV files for timings and decisions.

```sh
python3 -B -m experiments.locality.trial_view --v15r1 v15r1.html
python3 -B -m experiments.locality.trial_view --installed installed.html
python3 -B -m experiments.locality.trial_view --dispatch dispatch.html
python3 -B -m experiments.locality.trial_view --rows rows.html
python3 -B -m experiments.locality.trial_view --sparse worker-comparison.html
python3 -B -m experiments.locality.trial_view --row-history origin-comparison.html
```

[default_model.py](default_model.py) converts one completed ordinary
Durante report to an estimate of **uninstrumented CPU nanoseconds on
the registered GCE Milan workers**. All problems and languages use the
same coefficients. The price calculation uses only work counters. Problem,
binary, input size, language, CPU duration and deadline never select prices.

**Keep native judging enabled.** On [three ordinary worker replays](#direct-counts-and-actual-worker-reports),
the estimate matched all **624 distinct unanimous CPU decisions**
across 254 of the 255 executable and input pairs. One pair had only
split votes. The two Milan boots agreed on
249 timeouts and 375 finishes. We excluded 12 limits with mixed votes.
The worker ran each diagnostic to completion on a separate host.
The sampler shares the guest address space.

This is largely a regression result. The latest two groups added
[96 unanimous limits](#native-judge-outcomes). On a separate timing
check of [187 new pairs](#additional-milan-tests-through-the-worker),
173 estimates were within 30% on both boots. All 14 misses had a
first-boot median below 10 ms. The same prices missed 134 local timeouts
in a [different CPU and launch environment](#same-input-under-the-local-worker-clock).

For the separate question of whether Durante **ranks solutions like
a CPU**, see the [16-problem comparison](DEVICE.md). It uses the first
ordinary measurement, unchanged prices, paired native executions and
actual verdicts on common limits. Both worker estimates ranked 169/177
pairs with disjoint timings correctly. On fixed deadlines separating
the two solutions the first estimate got both decisions right 98/151
times, compared with 141/151 and 137/151 for the first native votes.
See also the [dependent-load experiments](GUARD.md). Inspect each solution,
the two CPU clocks and the largest contributions to the predicted
difference in an offline viewer. Pass a new file name for the HTML.

```sh
python3 -B -m experiments.locality.device_study --brief --html comparison.html
```

Run from this checkout with Python 3.11+ and NumPy. Replay uses local
archives and requires no guests, credentials or network. Omit `--brief`
for the per-panel diagnostics, counterexamples and timing comparisons.

```sh
OPENBLAS_NUM_THREADS=1 python3 -B -m experiments.locality --brief
```

## Estimate a run

Run from the root of this checkout with Python 3.11 or newer. This path
uses only the standard library and the frozen [model](model.json).

```sh
python3 -S -B experiments/locality/default_model.py --report result.json --limit-ms 1000
python3 -S -B experiments/locality/default_model.py --report - --jsonl < results.jsonl
```

Use a completed `durante run` result, an Aonohako execution result, a
collector summary or the worker's `work_measurement` object. Prefer the
full result for validation of the exit status, cleanup or budget receipt
when present. A collector tree with an explicit nonzero root exit is
ineligible. Children may have separate exit statuses. A single MOVS
or STOS entry covers its entire request above each span threshold
(1 or 16 MiB), and zero bytes at or below it. The reader also checks
minimum coverage across multiple entries. Positive coverage includes
at least one entire request that crosses the span. Each remaining entry
can leave at most one span of bytes unmarked. Even a zero-length REP counts
as one instruction. A short-case median can belong to an automatic
observation's native primary. An explicit measurement cannot select
among such repeats. JSONL reads one result per line, loads prices once and stops
on the first error. Earlier output lines remain valid.

Use the ordinary instruction and REP counter, default dispatch and host
CPUID. The table identifies the original v15 installation. See
[v15r1 identities](V15R1.md#reproduce-the-installation-and-schedules)
for the newer worker. Each report must match one complete installation.

| Item | Value |
| --- | --- |
| Durante client source | `5d64073ea5b93b946d93f528f6c0e0e454d5f05c` |
| GCC 14 worker client SHA-256 | `646c37af4b04f3a82091aa32be9c06f624bd7a615fa8d5330c7040d67672860f` |
| GCC 12 comparison client SHA-256 | `fe77bd9687eab6dbf24e17661c38fbc44ee9fb5c034c5d885a3d4efc0077b91e` |
| Model SHA-256, canonical JSON | `a30d8beb9a8f1341ca3ba2a0b3a1e78fe8206c399dad13b79e717fdb246206bd` |

Aonohako needs the opt-in v15 or v15r1 build and families `cpp,native`.
Set `"work_measurement": true` for a direct measurement. The main
worker studies cover CPP20 and RUST2024. A separate local check also
covers C17, FORTRAN2018 and PASCAL. A Go run that fails during shutdown
cannot supply an estimate.
When automatic observation is already enabled, the estimator also accepts
the complete native response with its `work_measurement_observation`.
Only version 1 batch observations are eligible. A successful replay
must match the native output for AC or WA. After a native CPU timeout
it must match the expected output. Only the replay counters are priced.
A calibrated timeout needs both raw and normalized times. The reader
recomputes the integer scale and each rounded time, rejects saturation
and checks any failed short-case repeat. The last failure must match
the primary, with no median selected. The simulation limit may differ
from the original request limit. Native CPU times, scores and verdicts
never enter the price formula.

The [calibrated response test](test_timeout_evidence.py) replays
[72 local worker replies](observed-calibrated.json.gz) on four inputs
from the solver matrix. One worker calibrated at startup and used
short-case sampling. For each input we tested the correct and an
incorrect answer with ample limits, a 1 ms limit and 15 requests near
the first normalized reading. Of 40 native CPU timeouts, four occurred
on the second execution and two on the third. The other replies were
28 accepted medians and four wrong answers. Pricing each full response
at the request limit, 1 ms and 20 s always matched pricing only its
ordinary replay. This checks receipt handling and adds no Milan labels.

To check your own native grading results, save one full automatic
observation response per line. An optional top-level `limit_ms` on
each row should copy the effective CPU limit from that request's
`limits.time_ms`. The response's `time_ms` is elapsed time.

```sh
python3 -S -B -m experiments.locality.observations observations.jsonl
```

This comparison accepts single, unnormalized worker samples with a
CPU accounting source and positive nanoseconds. An annotated native
limit must be between 1 and 600,000 ms. Without a label, there still
must be a possible native limit. If present, the split helper baseline
must sum to its total. Process milliseconds truncate the full wait
time before subtracting the helper. The selected CPU time rounds up. A malformed or mixed
stream fails with a line number. Keep different processors and worker
configurations in separate streams. Every response counts once, including
repeats. The completed group compares estimates to native CPU on accepted
and wrong answers. A CPU timeout contributes only to the timeout count
and, if labeled, the deadline comparison. A false pass means a missed
CPU timeout regardless of output correctness. A false timeout means
the native solver finished in time. Only labeled rows contribute to
these comparisons. They provide a local check against individual runs,
which can vary more than the registered medians.

`distance_to_limit_pct` reports errors by absolute distance of the
prediction from the limit, divided by the limit. The labels `5`, `10`,
`20` and `30` are inclusive upper bounds in percent. Each annotated row
enters only the first applicable bucket or `over_30`. Equality passes.
Use these buckets to check how many limits actually challenge the
estimator when a stream has many generous or tiny limits.

The worker installation receipt must match the source/client pair,
launcher, core and patches. Historical reports from the calibration pair
are also accepted. The worker family alone cannot identify the source
language. Explicit `lang` and `language` annotations on the result and
report must agree with each other and the family. A direct execution can
be Accepted or Wrong Answer. A completed raw-limit diagnostic has outer
status Container Initialization Failed and a separate output comparison.
When CPU nanoseconds and milliseconds are both present, milliseconds
must equal the ceiling of nanoseconds. Only a single batch clock is
eligible. A nonempty per-role CPU list, step list or match result rules
out a batch estimate. In a raw-limit diagnostic the raw CPU counters,
when supplied, must agree with the worker counters even if the receipt
omits the limit values.
The JSON field `reference_cpu_platform` identifies GCE AMD Milan.

A work object in isolation does not prove successful execution, output
comparison or budget status. Standalone summaries lack installation
evidence. Verify the binary separately when `installation_matched` is
false. The estimator rejects conflicting envelopes, observed signals,
incomplete REP coverage, partial records, clock stops, fixed CPUID and
optional latency or operand-byte measurement.

* `estimated_cpu_ns` rounds up once after summing integer products.
  `estimated_cpu_ms_ceil` rounds up to milliseconds. Equality fits under
  an optional whole-ms limit. Changing the limit cannot change the estimate.
* For a positive `limit_ms` on the result, `simulated_over_limit` compares
  the unrounded millisecond value against the deadline. `--limit-ms`
  overrides the annotation for every row. The optional `simulated_verdict`
  combines that decision with checked output evidence and can be
  `Accepted`, `Wrong Answer` or `Time Limit Exceeded`. A bare counter
  report yields the time comparison only. The development band can
  straddle the deadline even when the estimate itself is below it.
* `development_p95_band_ns` divides and multiplies by 1.911, the outward
  rounded 95th percentile of two-sided error factors in the original
  development folds with the current prices. Applied to revised counts
  it covered 984/984 development, 87/87 earlier worker, 18/18 standalone
  Rust and 64/64 parallel worker medians. It gives no coverage guarantee.
* `outside_training_support` lists priced inputs above the calibration
  maxima. `priced_from_controls_only` identifies terms seen only on
  traversal controls. Empty lists do not establish accuracy.
* `rep_locality_available` distinguishes reports with REP spans.
  `priced_from_rep_prior` lists charged span terms. The original fit
  contains no large REP operations. `rep_entries_without_setup_price`
  reports the MOVS and STOS entry counts. The model charges instructions
  and bytes but lacks a separate per-entry setup price.
* `trusted_verdict_eligible` is always false. The 48-byte work page still
  publishes instruction and REP byte totals. It has no sampled inputs or
  startup price. Aonohako judge and shadow modes require separate policies
  and fixed CPUID.

## Accuracy

The target is the median uninstrumented CPU time for each executable
and input. **Work** prices one process tree, instructions, MOVS bytes
and STOS bytes. **Ordinary** also uses the samples and REP spans from
that same run. Both models share the development problems and four
original traversal controls. The ordinary fit has four more traversal
controls. Arrows show work → ordinary. Each error is absolute, divided
by the native median. The last column accepts the larger of 30% and
10 ms. Keep the panels separate. Some solvers and time boundaries recur.

| Input set | N | Median error | p95 error | Within 20% | Within 30% | Within 30% or 10 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development, problem folds | 984 | 24.17% → 9.93% | 67.44% → 26.19% | 430 → 819 | 569 → 958 | 761 → 976 |
| Same inputs, panel folds | 984 | 29.96% → 11.37% | 71.72% → 27.82% | 318 → 773 | 493 → 953 | 719 → 972 |
| Earlier Aonohako worker | 87 | 37.25% → 11.75% | 91.69% → 29.56% | 29 → 60 | 37 → 83 | 54 → 86 |
| Standalone Rust | 18 | 55.26% → 13.56% | 67.80% → 24.13% | 0 → 13 | 3 → 18 | 4 → 18 |
| Parallel worker | 64 | 24.25% → 7.63% | 52.70% → 28.55% | 28 → 53 | 35 → 61 | 60 → 64 |
| Known solvers, new sizes | 52 | 29.36% → 5.42% | 95.63% → 15.26% | 16 → 50 | 28 → 51 | 30 → 51 |
| Known solvers, mixed inputs | 32 | 27.34% → 20.13% | 87.46% → 30.47% | 15 → 16 | 17 → 30 | 26 → 32 |
| Standalone working sets | 13 | 67.84% → 10.50% | 79.53% → 22.87% | 0 → 12 | 1 → 13 | 1 → 13 |
| GCE Rome C++ transfer | 6 | 47.55% → 14.75% | 76.59% → 89.16% | 1 → 4 | 2 → 4 | 3 → 4 |

The same problem-fold predictions give these results by language. The
812 C++ inputs have more weight than the 172 Rust inputs in the combined
row. In particular, the combined p95 hides a Rust p95 above 30%.
Different problem mixes can account for part of the gap.

| Language | Inputs | Median error | p95 error | Within 20% | Within 30% |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPP20 | 812 | 9.24% | 24.90% | 696 | 797 |
| RUST2024 | 172 | 13.50% | 31.60% | 123 | 161 |

### How well does it cover a typical problem?

Giving each problem or each language the same weight changes how much
a large group contributes. These figures use the **same estimates**
within each row. The separate search excludes the held-out problem
from penalty selection as well as fitting.

| Problem folds, within 20% | Inputs | Equal problem weight | Equal language weight | All inputs within 20% | Fewer than half within 20% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Shared penalty search | 819/984 | 84.70% | 78.61% | 36/74 | 7/74 |
| Separate penalty search | 814/984 | 84.27% | 78.31% | 36/74 | 8/74 |

In the separate search, 691/812 C++ and 123/172 Rust estimates were
within 20%. At 30% the corresponding counts were 797 and 161, giving
97.31% with equal problem weights and 95.88% with equal language
weights. The problem mix matters. The ten problems with only Rust
solvers had 85/133 inputs within 20%, or 65.97% with equal problem
weights. For the [four shared problems](#existing-solvers-on-identical-inputs)
the original 78 pairs had 73 within 20%, or 93.61% with equal problem
weights. These four problems give limited evidence about the other ten.

The first eight rows of the main table use GCE Milan. The sampler evolved after reviewing
results on these workloads. The folds check price fitting with the
problem or data source held out. They do not hide those examples from
client development. The first [matched deadline results](#native-judge-outcomes)
tested transfer at the time that panel was opened. The separate
[new seed comparison](#new-inputs-for-eight-known-solvers) also used a
fixed client and price table.

### One CPU limit across a submission

[Group the observed inputs](submission_cpu.py) by executable within
each measurement panel. A submission fits a common per-input CPU limit
only if every input fits. Its simulated peak is the largest estimate
over its inputs. Compare it with the largest of the per-input native
medians. Choose these maxima independently, keeping the same estimates
used above. We exclude the three standalone binaries with one input.

| Observed suite | Binaries | Inputs | Peak within 20% | Peak within 30% | Stress limit | Missed / false timeouts | Uncertain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development, problem folds | 79 | 984 | 56 | 76 | 30 ms | 4 / 3 | 3 |
| Earlier worker | 25 | 87 | 16 | 24 | 113 ms | 2 / 1 | 0 |
| Standalone Rust | 5 | 15 | 4 | 5 | 165 ms | 3 / 0 | 1 |
| Parallel worker | 8 | 64 | 7 | 8 | 12 ms | 0 / 1 | 0 |

A native finish requires every reading of every input to fit, including
ties. A timeout requires at least one input whose fastest reading exceeds
the limit. Other suites are uncertain and contribute no errors. This
works without aligning the repetitions of different inputs.

The stress limit is the smallest legal whole millisecond exposing the
most errors across the panel, chosen **after** prediction. The JSON
also gives results for 10, 100 and 1,000 ms. At 100 ms the development
panel had 61 finishes, 14 timeouts and four uncertain suites, with no
errors among the 75 unambiguous outcomes. The earlier worker had one
false timeout at that limit. These constructed suites test CPU limits
on completed samples. They omit output grading and may cover only a
subset of the inputs a real submission would face.

### What each comparison tests

* The 984 development inputs cover 74 problems. All inputs of 60
  problems met 30% in problem folds. On 104 medians of at least 100 ms,
  102 met 30%. [Panel folds](__main__.py) also leave out a whole
  acquisition before choosing the penalty or fitting prices. Expanded,
  long and transfer stay together because they share solvers. In the
  order of the development table below, the four counts within 30%
  were 201/216, 127/128, 499/512 and 126/128. Of the long runs, 99/104
  met 30%.
* [Earlier timing](independent105.jsonl) has seven native `wait_rusage`
  readings per worker input (55 C++ and 32 Rust) and six `wait4` readings
  per standalone Rust input. [The loader](independent.py) excludes
  development problems, sources, executables and inputs. On the worker,
  21/25 problems met 30% across all inputs. The at-least-100-ms subsets
  scored 13/14 on the worker and 7/7 standalone. The one longer miss
  was Scrivener with interwoven pages. The median was 191.609 ms on
  Milan and the estimate was 132.002 ms, an underestimate of 31.11%.
  The threaded coprime census took 142.397 ms and the first estimate
  was 131.315 ms. Only the first measurement counts toward accuracy.
* [Parallel worker](parallel64.jsonl) has eight disjoint problems and 448
  native readings, split evenly by language and by SIMD versus threaded
  workloads. All four medians over 33⅓ ms met 30%. None reached 100 ms.
  **54/64 medians were at most 10 ms.** A prediction of zero would pass
  the absolute tolerance on those. Only 6/8 problems met 30% on all
  inputs. The absolute p95 error was 4.751 ms.
* [Size transfer](size_transfer.py) covers 52 more inputs to 11 known
  solvers. All 25 runs of at least 100 ms met 30%. All 36 adjacent ratios
  met 30% and the 34 pairs with disjoint native ranges were ordered
  correctly. The absolute p95 error across the 52 was 84.884 ms.
* [Mixed transfer](mixed_transfer.py) covers 32 inputs to 18 known
  solvers with seven native repetitions each. Only 8/14 adjacent ratios
  met 30%. The estimate correctly ordered 12/13 separated pairs. All
  four long inputs were from the same algorithm family.
* [Repeated boots](peer.py) give seven native readings per boot for
  each request. On the sensitivity panel one ordinary estimate met 30%
  on both boots for 39/48 inputs.

* [Timing boundary](standalone21.json.gz) compares 21 C++ worker inputs
  with the same executables and stdin run under standalone `wait4` on
  another Milan VM. Each boundary has seven native observations. Every
  worker median exceeded its standalone counterpart. The median paired
  difference was 2.051 ms. A whole-ms limit could separate all seven
  runs at each boundary on 14/21 inputs. A single prediction per pair
  met 30% on 20/21 worker and 14/21 standalone medians. All six
  changes of coverage involved repeated copies or fills. Host and
  launch conditions also differed.
* [Implementation order](orders.py) compares solvers on the same
  problem and input. Count a pair only if all native readings for one
  were faster than all readings for the other on both boots.

* [Working sets](working_set.py) exclude three calibration cases from
  the original plan. The 13 standalone targets include eight of at
  least 100 ms. All eight met 30%.
* [Rome](rome.py) uses one historical AMD EPYC 7B12 worker, six CPP20
  requests and 18 uncensored readings each. A check on the final six
  readings reuses part of that evidence. With the Milan prices, 10/12
  actual CPU deadlines matched across three replies apiece. One
  timeout was missed and one finish was classified as a timeout.

### Separate Milan evaluations

The [transfer replay](transfer.py) keeps each first observation, including
prototypes whose schema differs from the final one. Later runs on a
known panel are regression evidence. Native receipts, inputs and the
price table stay fixed. The timing table uses the median of the primary native
samples. Separate paired comparisons also check the second boot.

| Set | N | First within 30% | Final within 30% | Final median | Final p95 | Final within 30% or 10 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Query order](query_order.py) | 19 | 7 | 18 | 15.25% | 24.29% | 18 |
| [Division](division.py) | 11 | 6 | 11 | 5.66% | 12.72% | 11 |
| [Scrivener and Wall](contest_transfer.py) | 74 | 54 | 67 | 14.73% | 38.51% | 67 |
| [Division controls](divide_controls.py) | 7 | 1 | 7 | 16.94% | 27.22% | 7 |
| [Paired limits](paired_limits.py) | 9 | 7 | 9 | 3.06% | 18.70% | 9 |
| [Component inputs](component_holdout.py) | 6 | 4 | 6 | 7.53% | 13.83% | 6 |
| [Native programs](native_holdout.py) | 30 | 17 | 28 | 10.40% | 41.69% | 28 |
| [Named worker inputs](named_inputs.py) | 4 | 4 | 4 | 10.60% | 17.45% | 4 |
| [Contest implementations](contest_holdout.py) | 36 | 17 | 21 | 24.15% | 89.72% | 36 |
| [Additional deadlines](deadline_holdout.py) | 54 | 48 | 54 | 6.60% | 16.18% | 54 |
| [Deadline margins](margin_holdout.py) | 32 | 27 | 32 | 5.00% | 16.96% | 32 |
| [Alternative implementations](alternative_holdout.py) | 8 | 2 | 4 | 42.40% | 69.59% | 8 |
| [Later worker requests](worker_holdout.py) | 43 | 38 | 40 | 4.39% | 31.96% | 41 |
| [Matched deadlines](envelope_holdout.py) | 36 | 35 | 36 | 4.76% | 15.07% | 36 |

On both boots, 67/74 Scrivener and Wall estimates met 30%, and 19/20
stable Scrivener pairs were ordered correctly. Five of seven stable
comparisons with other implementations had the right order. On the
36 contest inputs the work estimate placed 23 within 30%, versus 21
with sampling. Relative accuracy can deteriorate on short inputs.

### Additional Milan tests through the worker

The [transfer replay](transfer_replay.py) checks 239 executable and
input pairs. The worker produced 238 accepted responses and one expected
wrong answer. We kept the first worker reports for [17 pairs](before-transfer-replay.json.gz),
[35 pairs](second-transfer-replay.json.gz) and [187 pairs](third-transfer-replay.json.gz).
The last group informed subsequent changes to the sampler. The table uses
the latest client and the first Milan boot. The largest change between
a direct and a worker estimate was 7.77% of the direct estimate.

| Test | Pairs | Direct median error | Worker median error | Direct within 30% | Worker within 30% |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Inversion counts](order_holdout.py) | 6 | 8.57% | 8.58% | 5 | 5 |
| [Dijkstra variants](relaxation_holdout.py) | 6 | 28.67% | 29.22% | 3 | 3 |
| [Radix implementations](radix_holdout.py) | 2 | 15.14% | 15.13% | 2 | 2 |
| [Known binaries on new inputs](milan_transfer.py) | 3 | 4.93% | 4.96% | 3 | 3 |
| [Capacity](capacity_holdout.py) | 9 | 17.22% | 17.23% | 8 | 7 |
| [LCS layouts](layout_holdout.py) | 6 | 17.68% | 19.43% | 6 | 6 |
| [Reference clock](clock_holdout.py) | 20 | 7.04% | 6.89% | 20 | 20 |
| [Shapes](shape_holdout.py) | 70 | 6.64% | 6.50% | 70 | 70 |
| [Inventories](inventory_holdout.py) | 67 | 8.36% | 8.65% | 65 | 65 |
| [Sizes](size_holdout.py) | 33 | 7.47% | 7.52% | 30 | 30 |
| [Widths](width_holdout.py) | 17 | 11.67% | 11.88% | 10 | 10 |

The radix and three known-binary inputs use worker CPU receipts.
The other rows use standalone `wait4`. The 35 capacity, layout and
reference-clock pairs met 30% on both boots for 25 at first exposure
and 33 on the current worker. The current count includes 21/23 pairs
on familiar binaries and 12/12 on then-new binaries.

**The last four groups are a separate transfer test.** These pairs use
22 known C++ executables and 103 distinct input strings. The 187 pairs
were absent from the preceding 3,191 pairs. Each boot provided 1,243
native readings. One coin problem accounts for 154 pairs. Excluding all
inputs used as source-study anchors leaves 166/178 within 30% on both
boots. Counting each input equally gives 92.23% over all 103 inputs.
On 93 inputs all tested executables met 30%, on three some did, and
on seven none did. The original worker reached 98, 132 and 153 of these
187 pairs within 10%, 20% and 30% on both boots. The estimates below
use the same frozen prices on the revised counters. Relative to first
exposure, 20 pairs entered the 30% band and none left. All 20
used one executable. At 10%, 17 pairs entered and one left. At 20%,
22 entered across two executables and none left. These changes measure
progress on a known cohort. They give little information about a new solver.

| First native median | Pairs | Both boots within 10% | Within 20% | Within 30% |
| --- | ---: | ---: | ---: | ---: |
| Below 10 ms | 146 | 85 | 114 | 132 |
| 10 to under 20 ms | 20 | 18 | 19 | 20 |
| At least 20 ms | 21 | 11 | 21 | 21 |
| All | 187 | 114 | 154 | 173 |

On the first boot the median relative error was 7.52% and p95 was
33.26%. On the repeat they were 7.87% and 32.92%. Absolute p95 errors
were 3.143 and 3.267 ms. The two timing boundaries also differ.
The timer included the `setarch` wrapper for 143 pairs, of which
139 met 30% on both boots. Direct exec gave 34/44.

With hypothetical integer limits 10% either side of the reference,
143/173 stable pairs matched both decisions. There were six missed
timeouts and 24 false timeouts. At 20% margins, 159/166 matched both,
with two misses and five false timeouts.

We also applied **one common limit** to all 187 pairs. Among legal
whole milliseconds, we chose the smallest limit exposing the most
errors against all readings on boot one. Each pair contributes at
most once. We kept that limit, 5 ms, on boot two. Both boots gave
a unanimous answer on 176 pairs. The worker missed five timeouts
and predicted four false timeouts on them. Seven of the nine predictions
were within 5% of the limit. Letting each pair use a different
limit exposes 77 pairs with at least one such gap, including 66
within 30% of both medians. These are stress tests on completed CPU
samples. They provide neither a new native vote nor an estimate of
error frequency at production limits.

### Known solvers and inputs with two native timing sources

[Check the remaining combinations](anchor_reference.py) against the
3,412 previously registered executable/input pairs. The 23 frozen
capacity studies contain 223 rows and 138 distinct pairs. Of these,
21 pairs were unused. Five historical Aonohako studies also measured
15 reference pairs when setting deadlines for other solvers. Nine
overlap with the standalone set, giving 27 pairs across 10 binaries
and 11 distinct inputs. These are edit distance and coin change
programs. All binaries and inputs had appeared separately.

For each pair [price one ordinary worker run](anchor_replay.py). Use
the first result only. Compute the largest absolute relative error
against the required boot medians for that pair, then summarize across
pairs. No absolute tolerance is applied.

| Native reference | Pairs | Median of larger errors | Worst | Within 10% | Within 20% | Within 30% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Aonohako, both boots | 15 | 4.75% | 11.40% | 13 | 15 | 15 |
| Standalone `wait4`, both boots | 21 | 9.39% | 20.42% | 12 | 20 | 21 |
| Shared subset, all four medians | 9 | 11.97% | 20.42% | 3 | 8 | 9 |

The worker references use five 3,000 ms controls before the other
solvers and three after them per boot, 240 native times in all. The
standalone captures use five or seven times per boot, 230 in all. We
retain the first registration of a repeated pair within each source.
No shadow timing, alternative-solver verdict or new CPU vote enters
the comparison. The reference calls helped choose earlier deadlines,
so this is a test of additional combinations on familiar workloads.

For eight of nine shared pairs even the fastest worker run took more
CPU than the slowest standalone run. Dividing each pooled worker median
by its counterpart gives ratios of 1.041 to 1.136, median 1.102.
The launches occurred on separate Milan instances. This comparison
cannot isolate the cost of a worker. The largest range of the three
[worker estimates](anchor-replay.json.gz), including the [second](anchor-repeat.json.gz)
and [third](anchor-third.json.gz) passes, was 0.062% of the first estimate.

### A different solver on the same four connectivity inputs

[These references](snapshot_reference.py) came from one Milan boot with
SMT off. We rebuilt the registered `lazy_snapshot` binary, verified its
SHA-256 and checked all four outputs. Only the inputs and expected
answers carry over from the earlier connectivity study. Each native
median uses three `wait4` readings including `setarch` startup. The
[worker replay](snapshot_replay.py) uses one ordinary execution per
estimate and two further passes to measure variation.

| Input | Native median (ms) | First worker estimate (ms) |
| --- | ---: | ---: |
| Ordered | 31.061 | 43.084 |
| Shuffled | 34.316 | 43.924 |
| Braided | 61.359 | 91.948 |
| Tree | 54.491 | 76.709 |

The estimates put all six pairs in the right order. Their largest
range across the three worker passes was 0.02417% of the first
estimate. Even so, none met 20% and only one met 30%. A **hypothetical**
64 ms limit would have produced two false timeouts. All 12 native
readings were below 64 ms. These runs had no enforced 64 ms limit,
so they add no votes to the 624 unanimous decisions.

### New inputs for eight known solvers

[Four registrations](corpus_transfer.py) provide a further test of the
frozen worker and prices. The 160 inputs are distinct even after ignoring
the executable in the 1,810 earlier executable/input pairs. The programs
are familiar. Seven executables were in development and the eighth was
used in the Scrivener comparisons. Each has five sizes and four seeds.
[Input reconstruction](corpus_inputs.py) checks the source, binary,
generated stdin, expected output and worker request bytes. The
[receipt replay](corpus_receipts.py) validates all 2,800 trial and SSE
pairs in the four original panels. Only the 1,120 native CPU readings
for 100 CPP20 and 60 RUST2024 requests enter this comparison.

| Estimate | Median error | p95 error | p95 absolute | Within 20% | Within 30% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Work | 14.50% | 59.79% | 3.287 ms | 108/160 | 135/160 |
| [First, before the spacing change](before-corpus-transfer.json.gz) | 7.75% | 25.11% | 1.828 ms | 144/160 | 160/160 |
| Ordinary | 7.41% | 15.69% | 1.117 ms | 158/160 | 160/160 |
| Worker, first pass | 8.29% | 15.85% | 1.135 ms | 157/160 | 160/160 |

All 40 solver and size combinations met 30% on all four seeds.
The direct comparison ordered all 120 separated adjacent sizes correctly.
With hypothetical integer limits 10% above and below each native median,
150/155 stable inputs matched both decisions in direct runs. The worker
matched both decisions on 147/155. All errors were false timeouts.
These hypothetical limits contribute no votes to the real deadline comparison.

### Atlas requests through the ordinary Aonohako worker

The [Atlas registration](atlas_inputs.py) contains 2,150 CPP20 and
RUST2024 requests. Each has seven native readings on one Milan boot.
[Receipt verification](atlas_receipts.py) covers all 23,926 registered
runs across languages and all 12 workers on four boots. The 15,050
native C++ and Rust readings are timing labels. A separate single
metered execution per request used the local v15 HTTP worker with
address randomization and no live clock. All 2,150 answers matched.

Of these pairs, 1,144 were absent from the 1,970 earlier executable
and stdin pairs. These 1,144 cover 52 problems and 55 known executables.
All 1,132 distinct stdin hashes were new. The [first worker replay](atlas_first.py)
used client `dcb0d79` and the frozen prices before any of these additional
pairs were scored. The [original observations](before-atlas-replay.json.gz)
are bound to the same binaries, inputs, native readings and work prices.
Median error was 7.38% and p95 was 24.24%. The estimates were within
20% on 1,026 pairs and within 30% on 1,110. At 100 ms and above, only
8 of 27 met 20% and 22 met 30%. A later cut on those same first
observations at 20 ms gives 23 and 54 of 67 respectively.

The table replays the same requests on the current client. The three
duration groups overlap. Only the first replay tested those new inputs
without prior feedback.

| Native median | Pairs | Problems | Median error | p95 error | Work within 30% | Ordinary within 20% | Ordinary within 30% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All additional inputs | 1,144 | 52 | 7.00% | 23.75% | 1,003 | 1,041 | 1,115 |
| At least 20 ms | 67 | 8 | 22.20% | 42.45% | 23 | 29 | 60 |
| At least 100 ms | 27 | 1 | 23.58% | 43.07% | 7 | 8 | 22 |

The short cases dominate. 1,046 native medians were at most 10 ms.
Only 60 inputs passed the duration and spread checks below. Of these,
24 also met 20% error. All 27 long cases were coin problems.
Across adjacent new sizes 764/768 time ratios were within 30% and all
350 separated pairs were ordered correctly. Only 27 inputs had problems,
sources and binaries outside the development set. Of these, 24 met 30%.

Of 494 requests with two native measurements, 458 estimates met 30%
of both medians. Three pairs of medians had disjoint 30% intervals.

### The choice of CPU matters

[The paired hardware check](sapphire.py) matches the same 40 long
development inputs, six executables, 20 CPP20 and 20 RUST2024 requests
on an AMD EPYC 7B13 (Milan) and an Intel Xeon Platinum 8481C (Sapphire
Rapids). Each worker contributed seven accepted CPU receipts per input.
All native medians were at least 100 ms. Milan kept registration order
and Intel shuffled each round. Server, runtime and request digests match.
One development problem-fold prediction is reused for both targets.

| Target | Median error | p95 | Within 20% | Within 30% |
| --- | ---: | ---: | ---: | ---: |
| Milan | 8.49% | 22.09% | 35/40 | 40/40 |
| Sapphire Rapids | 20.35% | 37.33% | 19/40 | 30/40 |
| Both at once | — | — | 14/40 | 30/40 |

For **seven** LCS inputs the two native medians differ by more than
a factor of 1.5. No single number could meet both 20% bounds. All
40 pairs have intersecting 30% intervals. For 34 inputs some common
whole-ms deadline separates all seven Milan runs from all seven Intel
runs. Milan was faster in 27 and Intel in seven. Reusing the observed
Milan median itself as the Intel prediction would meet 30% on 26/40.
Use one specified reference platform for a portable simulation clock.
These historical pairs have different run orders and host configurations,
so the observed differences cannot be attributed solely to the CPU.

### Same host, different memory page settings

[One controlled study](page_policy.py) holds the binary, input, CPU,
kernel, layout and ordinary clock options fixed on a local EPYC 7B12.
Each program initializes a table of 32-bit integers, applies 64 updates
and optionally reads the whole table. The 105 cases cross GCC, Clang
and Rust with five operations and seven sizes from 1 to 64 MiB. A
multiplicity count checks each output independently.

The host allowed transparent huge pages. For each input we also disabled
them in the measuring process and its children. We alternated which setting
ran first, using six native launches and two ordinary measurements per
setting. All four reports had identical work counters on **105/105** inputs.
On **40** inputs no single integer estimate could come within 30% of both
native CPU medians. On **29** the two ranges were far enough apart that
even the closest two native runs left no possible estimate.

For example, the Clang 64 MiB constant fill took 12.78 ms with huge
pages allowed and 54.66 ms with them disabled. Median minor faults
rose from 816 to 16,659. The predicted time was 10.15 ms
in each case. The process setting permits huge pages without guaranteeing
that a particular allocation uses them. Fault counts are diagnostics.
They never enter the estimate. These results constrain a model targeting
both settings and add no Milan reference timings or judge decisions.

### Stricter timing and deadline checks

[The reference screen](reference_screen.py) applies the native duration,
spread and error cutoffs from Aonohako's `DefaultFitOptions`. Every native
reading must be at least 20 ms and the range must be at most 10% of the
median rounded up to ns. The error threshold is 20% with no absolute
floor. This is one prediction per input. A full qualification also needs
metered repeats, work spread checks and a matching execution contract.

| Set | Within 20% among qualifying native samples | A possible whole-ms disagreement among those samples |
| --- | ---: | ---: |
| Development, problem folds | 189/266 | 227/266 |
| Same inputs, panel folds | 184/266 | 234/266 |
| Earlier Aonohako worker | 18/28 | 24/28 |
| Standalone Rust | 12/15 | 10/15 |
| Parallel worker | 4/4 | 4/4 |
| Known solvers, new sizes | 26/28 | 24/28 |
| Known solvers, mixed inputs | 4/10 | 10/10 |
| Standalone working sets | 9/10 | 9/10 |
| GCE Rome C++ transfer | 3/4 | 4/4 |

The last column counts an input once if **some** legal whole-ms limit
from 1 to 600,000 separates the estimate from *every* native sample in
the same direction. Even a small error can do this on a long steady run.
These are possible disagreements. The next section uses observed verdicts.

### Limits of changing the price table

The [timing certificate](timing_certificate.py) uses the same 22
nonnegative priced terms as the estimator, allowing the prices to be
chosen freely after seeing the results. Of 1,135 disjoint Milan worker
inputs in development, the earlier worker and the parallel panel,
298 pass both native duration and spread checks. On those 298 the
following are lower bounds on the number of errors for **any one**
such price table, even when chosen in hindsight.

| Timing target | Outside 20% | Outside 30% |
| --- | ---: | ---: |
| Median of seven native readings | At least 11 | Exactly 1 |
| Any time between the lowest and highest reading | At least 8 | Exactly 0 |

For each target, [integer witnesses](timing_witnesses.json) show which
sets of inputs force an error. The 30% results also have matching
feasible solutions. The replay checks every term, bounds and rounding
with integers. These certificates do not change the prices. Different
counters or a nonlinear function could fall outside the bounds.

[Another bound](launch_bounds.py) asks how many of the 187 additional
pairs one common nonnegative launch price could cover on **both** boots.
The other 21 terms keep their frozen prices. For each input, intersect
the two timing bands, subtract the other charges in unrounded ticks
and count the maximum overlap of the permissible launch prices.

| Worker estimate | Frozen | Best possible with a different launch charge | Minimum misses forced by conflicts even if all 22 prices vary |
| --- | ---: | ---: | ---: |
| Within 10% | 114 | 114 | At least 11 |
| Within 20% | 154 | 156 | At least 4 |
| Within 30% | 173 | 177 | At least 2 |

At 30%, 13 estimates were high and one was low. The frozen launch
charge alone exceeds the upper endpoint for three pairs. Without a
launch charge 90 estimates are low. The last column counts disjoint
conflicts between nonnegative charges. It gives lower bounds on errors.

The two native launch boundaries help explain this constraint. On the
143 pairs timed with `setarch` inside `wait4`, the frozen prices met 30%
on 139 and the best launch charge alone could reach 139. For 44 direct
exec pairs the figures are 34 and 44. Only one executable occurs in
both groups. Comparing these ceilings does not isolate the wrapper's
effect. The [paired clock study](native_clocks.py) holds each binary and
input fixed. The estimator always uses one launch price.

A [separate check](monotone_bounds.py) allows any nondecreasing mapping
of the final predicted time, including ties. We gave the optimizer the
native times of all 187 pairs. It may change each of 185 distinct
estimates independently as long as it preserves their order. The last
column also requires every unanimous decision below to remain correct
on all three worker runs.

| Tolerance on both boots | Current worker | Best with native times known | Also preserving 1,872 decisions |
| --- | ---: | ---: | ---: |
| 10% | 114 | 151 | 149 |
| 20% | 154 | 175 | 174 |
| 30% | 173 | 180 | 180 |

For example, a 2,328,987 ns estimate must reach at least 2,006,900 ns
to meet 30% on both boots. A larger estimate of 2,352,753 ns must fall
to at most 1,430,000 ns. No order-preserving correction can satisfy both.
These are ceilings using known answers. Neither check exports prices or
a correction function.

## Native judge outcomes

A native request has six replies from two Milan boots. We compare the
same CPU estimate against every limit on a binary/input pair. A tie
passes. When a simulated run fits the limit, the complete output hash
and the request's oracle distinguish Accepted from Wrong Answer.
A timeout gives a lower bound on CPU and cannot supply a completion
time for fitting. We count the [six initial solvers](limits6.jsonl)
once, as part of the [earlier requests](contest.py).

The [second study](transfer_limits.py) includes 43 controls with changed
limits, wrong answers or altered request identities. All 43 matched.
Some algorithm families recur and 18 shared binaries lack source
identities. Later studies keep first measurements on new executable/input
pairs in addition to the final regression results. Earlier misses
informed changes to the sampler.

| Native panel | Pairs | Requests | Split | Earlier correct | Final correct | Missed TLE | False TLE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier and second | 66 | 163 | 1 | 153/162 | 162/162 | 0 | 0 |
| [Additional deadlines](deadline_holdout.py) | 54 | 70 | 0 | 66/70 | 70/70 | 0 | 0 |
| [Deadline margins](margin_holdout.py) | 32 | 109 | 7 | 92/102 | 102/102 | 0 | 0 |
| [Later worker requests](worker_holdout.py) | 43 | 99 | 3 | 91/96 | 96/96 | 0 | 0 |
| [Matched deadlines](envelope_holdout.py) | 36 | 125 | 1 | 120/124 | 124/124 | 0 | 0 |
| Original subtotal | 231 | 566 | 12 | — | 554/554 | 0 | 0 |
| [Edit distance](cutoff_holdout.py) | 14 | 56 | 0 | — | 56/56 | 0 | 0 |
| [Recombined pairs](recombined_limits.py) | 10 | 40 | 0 | — | 40/40 | 0 | 0 |
| All requests | 255 | 662 | 12 | — | 650/650 | 0 | 0 |

The first row uses the archived `4d0d177` comparison. First results for
the next four studies use `ef7d6fb`, `ee65cdd`, `6b225bc` and `9d0c415`,
respectively. The matched group was withheld until the sampler and prices
were fixed. All 36 executable/input pairs are disjoint from 1,774
previous pairs. Only four of 11 executable hashes and 11 input hashes
were new. This tests transfer to new pairs in two known algorithm
families. All four original errors occurred on edit distance.
The 125 limits give 750 replies. Another 216 measurements with generous
limits supply the uncensored timing targets.

### Different ways of counting

* On the original 231 pairs, direct ordinary pricing matched 3,358
  of 3,396 individual replies, including split votes. Pricing only
  startup, instructions and REP bytes matched 2,862. Repetitions are
  correlated.
* Counting one decision per unanimous request on those pairs gives
  554/554 versus 471/554. Ordinary pricing agreed on 308 accepted
  responses, 47 wrong answers and 199 timeouts.
* Grouping by executable, stdin and limit merges oracle or ID changes
  and gives 528/528 distinct CPU decisions versus 445/528. Both AC
  and WA count as a finish. Exclude the whole group when any two native
  replies disagree about timing out.
* Of those 528, 87 direct estimates and 87 first worker estimates were
  within 20% of the numerical limit. Distance is relative to the limit.
  The previously missed 26 ms finish on `18017/block2048` now costs
  25.859118 ms direct and 25.600012 ms on the first worker run.
  This input informed sampler development.
* The [two further registrations](cutoff_replay.py) added 576 native
  replies. The 14 edit-distance pairs use two new inputs. The ten
  recombinations use six known inputs and four familiar executables,
  with no pair among the previous 3,392. All four limits on each
  pair count as deadline tests, including the highest. None supply
  completion labels. These 96 distinct decisions add 32 accepted
  responses, 14 wrong answers and 50 timeouts.
* Together, there are **650 unanimous requests** (340 AC, 61 WA and
  249 TLE) and **624 distinct unanimous CPU decisions**. Twelve
  requests had mixed votes across the two Milan boots. The 255 pairs
  use 77 executable hashes and 54 distinct inputs. Including the split
  votes, the first worker estimate matched 3,932 of 3,972 individual
  replies. All 40 disagreements came from the 72 replies on split requests.

[The lower bound](score_native.py) uses 62 disjoint pairs of native
timeouts and on-time finishes. Each pair forces at least one mistake
for any nonnegative prices on startup, instructions and REP bytes alone.
The [margin certificate](margin_certificate.py) covers all 22 current
terms. No nonnegative prices can match all 528 decisions with a 4.00%
margin in the fixed-layout run. Across 16 runs per decision a 3.99%
margin is impossible. This test raises each native timeout limit and
lowers each finish limit by the given fraction. It leaves open smaller
margins or another representation.

### Changing the expected answer

For 13 of the 650 unanimous requests, the original judge expected
`-1\n` instead of the correct output. The original comparison reused the
work on eight matching executable and input pairs and checked the output
hash against each registered answer. A [separate replay](oracle_replay.py)
used the actual alternate answer on the worker. All three runs matched
all 13 wrong answers. They check the same native requests and add no
extra votes.

The [command-line test](test_oracle_replay.py) matches responses by
executable, input and expected-answer digests. Each pass covers 263
such combinations on 255 pairs. The CLI receives only the worker's
full execution result and the CPU limit. The test compares its AC,
WA and TLE predictions with the six native votes for each request
and tracks split votes separately.

### Correct output before an unsuccessful exit

Six [exit-code-1 controls](nonzero_reference.py) test the boundary between
a runtime error and a timeout. Two C++ successor programs each ran on
three input orders. With a 96 ms limit, two Milan boots returned 25
runtime errors and 11 timeouts in 36 native trials. Four pairs always
returned a runtime error and one always timed out. The pointer program
on the holdout input timed out five times and exited once.

In the [ordinary worker replay](nonzero_replay.py), a 20 s CPU allowance
let all six executions print the correct answer, finish counting and
exit with code 1. The worker reported six runtime errors. The public
estimator rejected all six full responses. The counters alone cannot
establish whether the native deadline would have interrupted the
program first. These cases contribute no predictions to the 624 limits.

### Direct counts and actual worker reports

[Three complete HTTP runs](worker_replay.py) each replayed the same
391 executable/input pairs through the packaged v15 worker. They used
normal address randomization, `work_measurement: true`, a 20 s CPU limit
and no live clock. The 331 CPP20 and 60 RUST2024 cases returned 369
Accepted and 22 Wrong Answer responses in every pass. Each output hash
was checked, including the wrong solvers' actual output. The first run
supplies each prediction. The others check repeatability.

These are completed diagnostic executions. We applied their estimates
to the **original** Milan limits and output oracles offline. No tight
limit was rerun to create new Milan votes. The worker's instrumented
CPU and wall readings never enter the estimate.

| Detection path | Correct requests | Correct distinct CPU limits | Missed timeouts | False timeouts |
| --- | ---: | ---: | ---: | ---: |
| Fixed layout, direct, original 231 | 554/554 | 528/528 | 0 | 0 |
| Ordinary worker, original 231 | 554/554 | 528/528 | 0 | 0 |
| Ordinary worker, two further registrations | 96/96 | 96/96 | 0 | 0 |
| Ordinary worker, all 255, each pass | 650/650 | 624/624 | 0 | 0 |

All 231 estimates differed between direct and first worker runs by up
to 4.621%. The only changed decision was on a **split** limit.
At 31 ms on `24223/ordered_set` the estimates were 30.461 and 31.406 ms.
Four native replies accepted and two timed out. Counting every reply
on the original requests gives 3,356/3,396 matches on the first worker
pass. Across three worker runs, 47/231 estimates were identical and
the maximum relative span was 7.733%. The largest change occurred on
`dc-ordered-block_dsu`. Its three estimates ranged from 5.230 to
5.668 ms, well below its smallest limit of 32 ms. The total instruction
count differed by 623 out of about 31.2 million. The branch changes
charged after the periodicity discount varied from 207 to 331.

Three independent worker replays also covered each of the two further
registrations. Absolute spans were at most 8,316 ns for edit distance
and 3,518 ns for recombinations. No unanimous CPU decision changed
across the three passes. The combined result reuses each estimate at
every registered limit for its executable and input.

### What the deadline tests constrain

[Check the range allowed by the votes](limit_coverage.py) for each
executable and input. A timeout requires an estimate strictly above
the limit. A finish allows equality. Of the 255 pairs, 112 have both
a unanimous finish and a unanimous timeout, 110 only a finish and 32
only a timeout. One has only split votes.

| Distance from limit | First estimate near, unanimous / split | Both native medians near, unanimous / split | Pairs with both a finish and a timeout near both medians |
| --- | ---: | ---: | ---: |
| ≤10% | 38 / 10 | 25 / 11 | 1 |
| ≤20% | 95 / 12 | 66 / 11 | 6 |
| ≤30% | 182 / 12 | 108 / 11 | 22 |

Distance is absolute and relative to each limit. Counts are cumulative.
The estimate column covers all 624 unanimous limits. Of the latest 96,
only two fall within 10% of the first estimate. The native columns use
the 165 pairs with separate ample CPU timings on both boots. Both
medians agreed with all 392 unanimous limits in that subset. Eleven
more limits split.

For those same 165 pairs, compare the first estimate and the entire
range of possible estimates allowed by the unanimous decisions. A
finite range starts one nanosecond above the greatest timeout limit
(or at 1 ns) and ends at the smallest finish limit. With no finish
there is no upper bound. A contradictory set guarantees nothing.

| Absolute error relative to each native median | First estimate on both boots | Guaranteed by matching all unanimous decisions |
| --- | ---: | ---: |
| ≤10% | 117/165 | 1/165 |
| ≤20% | 159/165 | 6/165 |
| ≤30% | 162/165 | 26/165 |

The last column requires **every** allowed integer prediction to be
within tolerance of both medians. It evaluates each pair separately.
A single price table need not be able to realize all the extreme
values at once.

### Can the live clock establish a timeout early?

[Replay the worker counts](refit_check.py) with just the fixed launch
price and the three totals available on the live page. These are lower
bounds on the final estimate because all remaining charges are
nonnegative. Compare to each limit strictly, after rounding up once.

On **each** of three replays, even the final totals crossed only
**32 of 249** unanimous timeout limits. Adding instruction and byte
counts together and charging them all at the cheapest of the three
rates reduced that to **4 of 249**. Neither calculation crossed any
of the 375 finish limits. The 12 split limits are excluded.

A final crossing puts an upper bound on the number of opportunities for
an early exit with this rule. It gives no evidence about when the first
crossing occurred, how much CPU was left, or whether the final report
would have passed validation. These are completed runs. Neither a
partial report nor a live count determines a verdict.

### How much can the estimate move?

For each of the 624 unanimous CPU decisions, [compare all three worker
estimates](cutoff_replay.py) with the original integer deadline. A shift
of **−117,588 through +396,588 ns**, inclusive, preserves every correct
decision when applied to all estimates. Two inputs determine the bounds.

* At 36 ms, the smallest estimate for the amount-first coin solver
  was 36,117,589 ns. Removing 117,589 ns gives a tie, which would miss
  the native timeout.
* At 26 ms, the largest estimate for the block2048 path solver was
  25,603,412 ns. Adding 396,588 ns still passes. One more ns gives a
  false timeout.

The next check lets each estimate move independently in either direction.
For a percentage, round the permitted change down to whole ns. Count a
decision once if any pass could become wrong, even if multiple passes or
oracle variants share the limit.

| Allowed change | Finishes at risk / 375 | Timeouts at risk / 249 |
| --- | ---: | ---: |
| ±100 µs | 0 | 0 |
| ±500 µs | 1 | 2 |
| ±1 ms | 6 | 5 |
| ±1% | 0 | 1 |
| ±2% | 1 | 1 |
| ±5% | 5 | 4 |
| ±10% | 18 | 20 |

These are sensitivity checks. They use no new native votes, apply no
correction to the model and give no probability of a future error.

### When the development band fits on one side

The [development band](#estimate-a-run) covers times from the first
estimate divided by 1.911 to that estimate multiplied by 1.911,
rounded out to whole ns. Count a limit as one-sided if the upper end
finishes or the lower end times out. A tie finishes. Count only
unanimous native CPU limits.

| Reference | On one side | Missed timeouts / native timeouts in this group | False timeouts / native finishes in this group |
| --- | ---: | ---: | ---: |
| [Milan replay](cutoff_replay.py) | 301/624 | 0/84 | 0/217 |
| [Local EPYC 7B12](crossover_replay.py) | 104/349 | 3/3 | 0/101 |

The local comparison uses a different set of limits around local
medians. The band covered 175/187 local medians. Two inputs account
for all three one-sided errors. In one case the estimate was 4.365 ms
and even the upper end was only 8.342 ms. All three native runs timed
out at 9 ms. A decision outside the band can still be wrong.

### Repeat the closest decisions

[Select a limit](close_replay.py) if a change of at most 1 ms or 5% of
a recorded estimate can change the decision on any of the original
three passes. The union gives 13 different inputs, eight finishes and
five timeouts. Freeze the inputs and limits before replaying them.

For each input, [repeat both paths](close-replay.json.gz) with ASLR
enabled. Rotate all 13 inputs through every position and reverse which
path goes first at each position. The direct path sets `work_measurement`.
The automatic path runs natively and checks the metered replay against
native output. Each path returned 286 accepted answers and 52 wrong
answers under a 20 s allowance. Apply the original Milan limits offline.

| Path | Matches | Closest timeout above 36 ms | Closest finish below 26 ms | Largest range for one input |
| --- | ---: | ---: | ---: | ---: |
| Direct | 338/338 | 115,654 ns | 160,703 ns | 241,219 ns |
| Automatic | 338/338 | 114,241 ns | 396,588 ns | 8,119 ns |

The timeout margin includes the last ns needed to exceed the limit.
The reported slack subtracts it because a tie finishes. These are
26 repeats per path on each of 13 existing labels. They test stability
and supply no new native votes or independent test problems.

### Repeatability

[Repeated measurements](limit_stability.py) used two fixed layouts
and three normal ASLR launches on each of the 231 pairs. The two fixed
runs matched on every work vector. The separately built GCC 12 client
also matched the GCC 14 worker on all 231 fixed-layout observations,
excluding measured CPU and wall time. Only the GCC 14 worker enters
the five-run count. No unanimous CPU decision flipped.

| Inputs | Identical estimates on all five | Largest span | Largest relative span |
| --- | ---: | ---: | ---: |
| Original | 56/66 | 47,085 ns | 0.188% |
| Later | 150/165 | 1,132,128 ns | 0.853% |

A [separate check](phase_stability.py) varied the number of environment
variables across eight launches on each of 391 inputs. Across inputs
the median relative span dropped from 2.154% to 0.215%, p95 from 6.185%
to 1.991% and the maximum from 36.588% to 6.017%. On the original
528 unanimous decisions, three flipped with the historical sampler.
None flipped with the current one. Environment changes can affect
startup as well as sampling.

A [worker path check](workspace_paths.py) took the six inputs whose
estimated CPU spread exceeded 1% of their first estimate over the
original three worker passes. Each was paired with a distinct control,
preferring the same binary, then the closest median on a log scale
within the same language. No new native timing or decision labels
enter this comparison.

We repeated each request 32 times with the root `/work/worker` and
16 times each with `/work/workr` and `/work/work`. The first and third
schedules used CPU 5, the middle one CPU 7. Each round shuffled the
12 requests. An observer sampled the two random suffix lengths while
the isolated worker ran. Only the first suffix belongs to the run
directory. The second belongs to its measurement directory. The
worker, solver, stdin and ordinary measurement options stayed fixed.
ASLR remained enabled.

Across [768 responses](workspace-paths.json.gz), the largest per-input
range divided by its median was 7.77%. Grouping the same measurements
by run path length reduced the largest within-group range to 0.20%.
For `dc-ordered-block_dsu`, the median instruction count on 36-byte
paths exceeded that on 34-byte paths by 623. The guest sees the path
in multiple environment variables. The recorded differences do not
identify which allocator or library path changed. No directory length
or identity enters pricing. Replay with
`python3 -B -m experiments.locality.workspace_paths`.

The [address layout comparison](solver_layout.py) tests a separate
source of variation. From the [96 solver combinations](solver_matrix.py),
six showed a spread above 1% in at least one of eight four-run worker
series. We paired each with the other algorithm for the same input and
language. The selection recordings include four request-handling builds
with direct measurement and automatic observation. That selection
deliberately concentrates on unstable cases.

We ran all 12 cases locally with the same executable paths, child
environment, one-page input pipe and CPU. Each had 24 repeats under
each combination of fixed or randomized address layout and ordinary
or live publication, giving [1,152 launches](solver-layout.json.gz).
The estimate repeated exactly for all 12 cases with fixed layout,
within each clock setting. Under normal randomization the largest
range relative to the median was 3.05% without the clock and 1.57%
with it. These are separate samples.

With the clock we could split instructions at the first blocking read.
Under randomization four cases varied before the read and four after
it, including one that varied on both sides. In the two Rust cases the
prefix had 24 different counts and the suffix was constant. Fixed
layout is a diagnostic control. Replay the archive with
`python3 -B -m experiments.locality.solver_layout`.

On [another logical CPU](cross_cpu.py), estimates stayed the same for
329/329 single-threaded inputs. On the 56 multithreaded inputs, 26 raw
work vectors and 25 estimates changed. The largest relative and absolute
estimate changes were 2.295% and 981,664 ns. No decision changed on the
54 distinct contest limits included in this check.

## Fitting and reproducibility

| Development captures | Inputs | Selection |
| --- | ---: | --- |
| [native216](native216.jsonl) | 216 | Expanded, long and transfer registrations, 108 C++ and 108 Rust |
| [fresh128](fresh128.jsonl) | 128 | Eight more C++ solvers, including 16 multithreaded cases |
| [atlas512](atlas512.jsonl) | 512 | Largest two size tiers of 32 other solvers, including four Rust implementations |
| [refine128](refine128.jsonl) | 128 | Fresh registrations, excluding 208 retests selected by earlier errors |

The 984 inputs cover 74 distinct problems. Each has seven native CPU
readings. All four panels contributed to development. Names such as
`reserved` in historical packets describe earlier studies. An [earlier
preview](test_preview.py) preserves the split before refinement entered
development. Four original walks with 12 native readings each contrast
linear versus scattered traversals with one versus four lanes. The
[second set of four](dependency_controls.py) has eight readings per walk,
small and large scattered working sets, each serial or parallel. No local
CPU time, wall time or instrumented CPU time contributes to a price.

[The protocol](../../docs/PROTOCOL.md#load-chain-locality) defines the
measurements. A sampled successor change can indicate varying control
flow. Inserting a 4 KiB region tag can indicate a cold access or table
turnover. These are proxies for behavior, without hardware miss counts.
With raw TLS, each thread has its own [tables](../../client/activity_types.h)
and a 16 KiB callback stack.
No sampled addresses leave the client.

The first fit minimizes squared relative error with each problem weighted
equally and an L2 penalty on scaled coefficient increments. Instructions
and both exact byte prices have positive floors. The first four walks
retain unit weight. Leave one problem out at a time and select the
penalty with the smallest mean absolute log error, weighting problems
equally. The candidates are 0.03, 0.3, 3 and 30. The selected value is
0.3. This step reuses its selection folds in the development comparison.
Refit all inputs once and round rates to ten significant digits and then
billionths of a nanosecond.

[The current model](model.json) preserves all except three far-hop
prices from [the original fit](basis.json). It replaces those three with
four nonnegative terms fitted on the eight walks only. Each multiplies
a serial or parallel far-hop count by region insertions capped at either
256 or 4,096. The model also keeps a saturating region-fill term and a
bounded interaction between successor changes and excess work. A minimum
of two aggregate counts need not represent co-occurring events.

For REP spans the model uses a fixed traffic assumption. Above 1 MiB,
the MOVS rate is at least twice the STOS rate. Above 16 MiB the
additional per-byte rates are twice the original STOS rate for MOVS
and once that rate for STOS. The largest observed MOVS and STOS totals
during fitting were only 18,872 and 32,320 bytes. Keep the extrapolation
and the missing REP setup cost in mind on copy-intensive workloads.

The calibration source is `44b3a129722676b2c69ee4418e6f2196c56f1a75`.
[Replaying the revision](revision.py) keeps original training counts in
every fold and substitutes current counts only for prediction. The
basis hash is `3afa105b8d19c3fa10b66beb79b3f4e11e2dec261fc7cb694334020a04df1c13`.
The current hash in the installation table includes the training
projection, prices and error factor. Improvements to the sampler followed
earlier measurements. Treat the familiar panels as regression tests.

In an earlier calibration check, 27 global adjustments used the same
training folds, an earlier client and eight traversal controls.
Adjustments to existing rates were bounded to one third of the original
rate. The candidates varied whether two memory costs shared rates, how
much to charge for overlapping counters and the loss on large errors.
Each used one of three penalties (0.3, 3 or 30). No time limit or verdict
entered the fits. Results are exploratory. The alternatives were evaluated
after inspecting these inputs.

| Folds over 984 inputs | Frozen procedure within 20% | Alternatives within 20% | Frozen procedure within 30% | Alternatives within 30% |
| --- | ---: | ---: | ---: | ---: |
| Hold out a problem | 766 | 775–826 | 942 | 937–950 |
| Hold out a collection | 737 | 726–755 | 944 | 923–943 |

All 27 improved the 20% count on the problem folds. On the four collection
folds all 27 reduced the 30% count and only one reduced p95 error, from
29.297% to 29.293%. None were adopted.

A [separate refit check](refit_check.py) uses the current counters to
train the same model on the same labels. It checks the original prices
against the frozen file. Both sides use current counters at prediction
time. In the last two rows the excluded inputs also stay out of penalty
selection. The first row reuses selection folds.

| Development split over 984 inputs | Original fit within 20% | Refit within 20% | Original fit within 30% | Refit within 30% |
| --- | ---: | ---: | ---: | ---: |
| Problem, shared penalty search | 819 | 868 | 958 | 954 |
| Problem, separate search | 814 | 868 | 958 | 954 |
| Collection, separate search | 773 | 789 | 953 | 929 |

In the nested problem comparison the refit moved 7 inputs inside 30%
and 11 outside. The corresponding counts on the four collections were
4 and 28. Median error per problem improved on 40/74 and 29/74 respectively.
Using all 984 labels to fit each set of prices, the refit went from
83 to 80 within 30% on 87 separate worker inputs and 61 to 63 on 64
parallel inputs. The refit improved the first-boot count from 175 to
176 out of 187 in the latest direct comparison. On **each** of three worker replays the refit missed
two timeouts and predicted three false ones among 624 unanimous limits.
The refit is diagnostic only. No verdict enters either price fit.

At fixed layout the [matched](matched.json.gz) and [current](revision.json.gz)
clients agree on MOVS and STOS totals across all 984 development,
105 earlier timing and 24 earlier deadline inputs. Instructions changed
on 194/984 and 53/105, including 194 single-threaded Rust inputs.
The 24 deadline inputs kept identical instruction totals.
[First-read probes](revision-startup.json.gz) repeated the comparison
twice on each of the 27 distinct single-threaded Rust binaries with
a 4,096-byte pipe. All post-read instruction counts matched on the
probed inputs. This isolates an observed startup effect on that set.
It does not prove equality on other binaries, paths or thread schedules.

[Another 40 probes](transfer-startup.json.gz) compare v14 with the current
client on **every** single-threaded Rust input from the size and mixed
transfer panels. On all 12 executables the post-read counts matched for
every input. Before the first read v15 differed by −4,939 to −36
instructions. It exactly accounted for each original whole-run difference.
This uses the benchmark's child environment, including the path and
locale. A one-page pipe can change how many reads are needed. Compare
the difference between clients, since the absolute totals can differ
from those of the original benchmark.

### Which inputs were withheld

The first 17 transfer pairs and the later 35 are regression comparisons.
The latest 187 cover [shapes](shape_holdout.py), [inventories](inventory_holdout.py),
[input sizes](size_holdout.py) and [widths](width_holdout.py). The
[worker replay](transfer_replay.py) pins the request order, executable
and input hashes and two sets of timing labels. These panels reuse
algorithms and binaries. They test new pairs.

We report deadline-only registrations separately. The [edit-distance](cutoff_holdout.py)
and [recombined](recombined_limits.py) checks use all the corresponding native
votes, including timeout votes on the most generous limit. A new local
[implementation comparison](solver_pairs.py) uses two new binaries,
new generators and real worker deadlines on a different processor.

## Mechanism checks

The [original analysis](analyze.py) replays a fixed-period prototype,
[clocked runs](results.json) and [plain runs](no-clock.json.gz). It
preserves the earlier scattered-pointer boundary failures. Use
[revision.py](revision.py) for the current client.

* [Working-set size](footprint.py) holds 65,011,739 instructions, a 64 MiB
  allocation and three executable hashes fixed. With the [earlier
  client](footprint-before.json.gz), every tested size from 32 KiB to
  64 MiB per lane count produced the same input vector. With the
  [calibration client](footprint.json.gz), single-chain region counts
  increased from 8 to 256, 1,075 and 1,456.
* [Register choices](chain_forms.py) use 127,926,298 instructions and
  32 KiB and 64 MiB working sets. A mask, a copy or both preserved the
  visited addresses but broke chain detection on the original client.
  The current client counts 2,562 serial pairs for all four forms and
  zero after an overwrite. The 64 MiB estimates span 195.28–195.92 ms.
  [Assembled tests](../../tests/locality_client.py) also cover partial
  register dependencies, masked reads, stack reloads, changed addresses,
  divider overlap, control flow and ordinary live-page publication.
* [Dependency controls](dependency_controls.py) reconstruct 16 GCE
  registrations on 14 distinct binaries. Four traversal binaries
  participate in pricing. Of the ten other binaries, nine met 30%. Median
  error was 14.33% and worst error 30.93%. The revised observations
  distinguish serial versus independent integer division chains
  (151.96 vs 77.99 ms predicted). Different operand values can still
  give identical counts and different native medians.
* [Stride testing](stream.py) crosses 48 loads and stores at equal
  instruction count (134,217,754) in all six orders, 864 launches.
  The earlier `b03b100` client gave one vector per operation. At a
  4,092-byte step, increasing the footprint from 16 KiB to 32 MiB
  changes both the load and store estimates. The replay lists the
  observations for each endpoint under `local_strides`.
* [REP motion](bulk.py) holds total volume at 512 MiB in 8 KiB chunks.
  [REP entry count](rep_entries.py) holds nonzero volume at 64 MiB,
  tests zero repeats and adds length-matched NOP controls.
* The [63 loop studies](__main__.py) test exact counters and repeatability
  independently of timing accuracy. The control panels use earlier
  clients as separate baselines. Some inputs informed sampler changes.
* In the [vector placement comparison](vector_host.py), the current
  estimate met 30% on 84/88 inputs when running alone and 45/88
  when sharing a physical core. For 32 inputs the two native medians
  have disjoint 30% intervals.

The [comparison spacing control](comparison_spacing.py) reuses one
static executable. It makes 4,194,304 comparisons in 58,730,778
instructions. Within each of 12 groups the address spacing varies, but
the page count, branch sequence and two output sums stay fixed. Six
orders of native, previous and current runs cover all 42 inputs in
756 launches. Each client must reproduce the sampled comparisons,
branch changes, pressure and load delay from the input bytes. The
largest ratio within a group is a check on sensitivity to address
layout. It fell from 9.679× to 1.009×. The largest native ratio was
1.063×. Absolute error on this local host remained large. The median
fell from 59.22% to 48.66%, and the number within 30% fell from
four to two. These local timings cannot establish accuracy on Milan.


The [rotating branch experiment](phase_rotation.py) isolates a source
of variation. A fixed interval of 1,024 regular samples can keep the
longer branch trace in the same part of a repeating workload. The
current client preserves the first interval, the minimum of 32 observed
changes and the 1,024-sample lifetime of evidence. Later trace starts
use a deterministic interval of 128 to 383 samples from the existing
per-thread sampling state. The underlying instruction sample positions
are unchanged.

At each of 20 cycle lengths, 12 rotations preserve the byte histogram,
total work, four sums and loop binary. The cycle has a repeating half
and a shuffled half. Each rotation runs in all six orders of native,
previous and current client, for 4,320 launches. For each length we
divide the maximum minus minimum time by the median across rotations.

| Lengths | Worst previous span | Worst current span | Worst native span | Current span smaller |
| --- | ---: | ---: | ---: | ---: |
| Nine pilot lengths | 165.85% | 14.31% | 5.36% | 8/9 |
| Eleven additional lengths | 38.89% | 27.09% | 10.73% | 6/11 |

Over all 240 rotations the count within 30% of local native CPU rose
from 208 to 240. All 132 rotations at the additional lengths met 30%
with both clients. A smaller worst span does not imply improvement
at every length.

Local controls used an AMD EPYC 7B12. The coefficients target GCE
Milan, so the local native times illustrate mechanisms and limitations.
They never contribute calibration labels.

## Cost, stability and transport

These [crossovers](cost.py) interleave native, v14 and v15 executions
on a shared host. Each ratio divides sums of per-input CPU medians. The
clock publishes progress for a live observer. It does not change prices.

| Capture | Clock | Inputs | v15 / native | v15 / v14 |
| --- | --- | ---: | ---: | ---: |
| [Expanded](expanded-plain.json.gz) | Off | 80 | 3.2243× | 1.0350× |
| [Expanded](expanded-cost.json.gz) | On | 80 | 3.6572× | 1.1023× |
| [Solver mix](revised-cost.json.gz) | On | 40 | 3.4358× | 1.0981× |

A [four-way comparison](clock-cost.json.gz) interleaved both clients
with and without the clock on these 80 inputs over 1,280 launches.
The v15 live to plain CPU ratio was 1.052×. All 40 C++ inputs kept the
same counters across clocks. On all 40 Rust inputs, v15 counted 2,140 to
2,443 fewer instructions with the clock. MOVS and STOS byte totals matched.
The median absolute change in the time estimate was 0.0134%, with a
maximum of 0.6401%. Each configuration repeated its own counters exactly.

A separate [startup check](clock-startup.json.gz) holds one input per
executable at its first read. With a 4,096-byte pipe, the instruction
counts after that read matched across both clients and clock settings
on all ten programs. Rust counted fewer instructions before the read
with the clock enabled. The five C++ prefixes were unchanged. These
counts compare runs with the same pipe size. Other sizes can change
how often a solver refills its input buffer.

A [separate matched comparison](publication_cost.py) of live publication
used 1,440 launches. On 38 single-threaded solver inputs and 80 expanded
inputs with identical counters, CPU ratios to the previous client were
0.992× and 0.988×. Elapsed ratios were 0.994× and 1.013×. These
observations include launch and instrumentation. They do not measure
the target Milan CPU or isolate the Go collector.

[Short invocations](invocation.py) use 24 orders of native, DynamoRIO
alone and both clients without the clock, for 960 launches. The same
executable handles the smallest and larger inputs for each language.

| Queens input | Native | Engine alone | v14 | v15 |
| --- | ---: | ---: | ---: | ---: |
| C++ 1 | 3.03 ms | 25.34 ms | 39.90 ms | 41.05 ms |
| C++ 13 | 46.63 ms | 86.91 ms | 141.20 ms | 150.62 ms |
| Rust 1 | 3.56 ms | 42.40 ms | 63.85 ms | 67.21 ms |
| Rust 13 | 47.66 ms | 105.92 ms | 179.49 ms | 188.37 ms |

Each cell is a local CPU median. For a short input a large part of the
cost is already present when loading the engine without a client. A
faster collector will not eliminate startup or translation time.

[The stability study](stability.py) compares five fixed-layout v15
executions for each of 128 development and 64 parallel inputs with one
randomized layout on the same logical CPU per group. See also the
[repeatability checks](#repeatability) for deadline inputs and cross-CPU
runs. The [packaged client](bridge.json.gz) gave the same report counters
in Aonohako and the Durante CLI with the clock on and off.

The [current HTTP/SSE study](parallel-http.json.gz) repeats the 64 parallel
inputs on embedded and forwarded Aonohako workers with and without
the live clock. These are the same inputs as the parallel panel. Do not add
them to the sample size. All 256 outputs matched. On a network-disabled
container's loopback, a recording proxy hashed the worker's work object
and execution receipt before forwarding. The controller returned the same
128 canonical work objects and 64 receipts. The live-clock diagnostic
envelope uses a raw limit and an ample work budget. A completed guest
returns execution state `complete` and outer status `INIT_FAIL` because
time and memory credit are disabled.

Separate launches include ASLR, path and scheduling variation. Work
object equality across a forwarding hop applies to the same execution.

The [automatic observation replay](observed-http.json.gz) uses the same
64 requests with normal native grading and automatic diagnostic replay
on both routes. For the longest input per language by native median,
it also replaces the expected answer and, separately, tightens CPU to 1 ms.
The primary outcomes were 128 accepted, four wrong answers and four CPU
timeouts. All 68 forwarded observations matched the worker's same-run digest.
Pricing the full reply and pricing only its completed contestant report
agreed on all 136 observations. These outcomes check the protocol.
They are excluded from the time-limit accuracy study.

The four native timeouts at 1 ms have no completion time. Across the
132 finishes on [two logical CPUs](observed-repeat.json.gz), median
absolute change from the first run was 10.13% for native CPU and 0.15%
for the estimate. Only 24 and 49 estimates, respectively, were within 30%
of local CPU time. Local primary CPU samples measure a different host
from the Milan target.

### Repeated Aonohako reference runs

The [standard Aonohako collector](triplets.py) ran each input in the
order native, metered, native, three times. All 405 executions used the
same local EPYC 7B12 worker configuration, the existing helper sandbox,
one logical CPU and normal ASLR. The host supplied the compiler and
library mounts read-only. The runtime digest names the base image.
The target of the estimate is still Milan.

Each input's target is the upward-rounded median of six native readings.
Every metered estimate must independently meet the error threshold.
The native checks require 20 ms minimum and at most 10% spread. The
work checks require at most 0.1% spread in instructions and total REP
bytes. We also check both MOVS and STOS individually. Spread is the
range divided by the upward-rounded median. For a zero median the
range must also be zero. The last column counts the inputs that met
the native, work, split and 20% error checks together.

| Group | Native checks | Work checks | All estimates within 20% | All within 30% | All numeric checks |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPP20 | 10/15 | 15/15 | 9/15 | 9/15 | 4/15 |
| RUST2024 | 0/15 | 12/15 | 0/15 | 1/15 | 0/15 |
| RUST2024 long | 11/15 | 15/15 | 3/15 | 6/15 | 3/15 |

All three groups passed every split check. Applying the same 0.1%
spread threshold directly to the estimated times gives 15/15, 1/15
and 15/15. That extra diagnostic is outside the numeric checks.
No fitted coefficient entered the ordinary prices.

### Local worker with actual CPU limits

[Four complete schedules](long_worker.py) on the local AMD EPYC 7B12
used 24 inputs each for CPP20 and RUST2024. These cover queens, sieving,
matrix multiplication with two loop orders, subset sums and partitioning.
Each schedule made 672 requests. For each input, seven native CPU
readings and one ordinary measurement were interleaved, then two actual
CPU limits were each tried three times. The limits were 90% and 110% of
that schedule's median, rounded outwards to whole milliseconds. The
estimator used the same Milan prices throughout.

| Schedule | Median error | p95 | Within 30% | Missed timeouts | False timeouts | Split limits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CPU 0, first | 35.66% | 49.52% | 22/48 | 35/47 | 4/46 | 3/96 |
| CPU 0, repeat | 34.83% | 49.62% | 22/48 | 35/48 | 4/43 | 5/96 |
| CPU 1, first | 35.50% | 50.97% | 21/48 | 30/42 | 3/47 | 7/96 |
| CPU 1, repeat | 36.33% | 51.26% | 20/48 | 32/44 | 2/34 | 18/96 |

The two [CPU 0](long-worker.json.gz) [schedules](long-repeat.json.gz)
repeat the same inputs as the [CPU 1](long-cpu1.json.gz)
[measurements](long-cpu1-repeat.json.gz). The host was shared. The
number of split limits and the number of misses varied substantially
between runs. Even choosing the best common multiplier separately
after each schedule leaves at least 25, 23, 26 and 17 errors respectively.
The last schedule had the most split votes and the fewest unanimous
limits, so its smaller error count also has a smaller denominator.
These checks cannot isolate the effect of changing the CPU.

[A second local worker study](toolchains.py) covers eight inputs apiece
for C17, FORTRAN2018, PASCAL and Go. Without changing prices, 4/8 in each
of the first three sets were within 30%. Median error was 32.21%
across those 24 inputs. All 56 native Go requests were accepted. All eight
metered Go runs printed the expected answer and then failed with exit 40
during thread synchronization. They supply no completion estimates.

### Same input under the local worker clock

[A fresh local crossover](crossover_replay.py) reused the last 187
transfer pairs on an EPYC 7B12. Each of three triplets had two native
executions and one ordinary measurement in rotating order. The first
measurement supplied the estimate. Three new native votes at each of
two whole-ms limits tested that estimate. Limits were 90% and 110%
of the six local native readings' median, rounded outwards. All 2,805
executions used the packaged HTTP worker with normal ASLR.

* Only 40/187 predictions were within 30% of the local median. Median
  absolute relative error was 37.93%. All 187 local medians exceeded
  their first Milan counterparts, with median ratio 1.64×.
* The estimate matched 215/349 unanimous local decisions. It missed
  134 timeouts and predicted no false timeouts. Another 25 limits had split
  votes. Both Milan medians also missed 131 of the same 134 decisions.
  Using the local six-run median itself would miss one. That check
  reuses the samples that determined the limits.
* A factor of 1.548× derived from the four older schedules above gave
  299/349 correct and 174/187 within 30%. It uses the median across
  the 48 inputs of each input's median of four native medians divided
  by its first estimate. Even a single factor chosen in hindsight
  leaves at least 43 mistakes here. The default applies no such factor.
* Dividing sums of per-input medians gives 6.03× native CPU and 1.77×
  elapsed HTTP time for the metered requests. Elapsed time includes the
  local client reading and hashing the response. Deadline trials do
  not enter these costs.

A [separate clock comparison](native_clocks.py) ran the same programs
2,992 times across four paths in rotating order, four trials per path.
The worker charged a median 1.158 ms more than direct exec with ASLR.
Disabling ASLR before the timer changed the median by +0.0195 ms.
Putting `setarch` inside the timer added 0.7305 ms. After matching each
original launch boundary, the median local to Milan ratio was 1.35×
for both boots after rounding. The experiment cannot
isolate the hardware effect from host load, environment and launch
differences.

### Comparing implementations on equal inputs

[The paired study](solver_pairs.py) crosses six tasks with four sizes
and two implementations. The [C++20](solver_pairs.cpp) and
[Rust 2024](solver_pairs.rs) programs read the task, size and seed
and generate data with xorshift32. Data generation is timed. The
[small reference checks](pair_oracle.py) include exhaustive merge,
spanning tree and subsequence searches, overlapping and repeated
patterns, and equal values. Registration checks all 30 small inputs
against these references and compares the two full answers on each of
the 24 larger inputs before any worker measurements.

| Task | Algorithm A | Algorithm B |
| --- | --- | --- |
| Ternary optimal merge | Minimum heap | Sorted leaves and a queue of partial sums |
| Minimum spanning tree | Kruskal with disjoint sets | Prim with a binary heap |
| Pattern counts | Aho–Corasick | Rolling 20-bit index |
| Sum over subsets | Block sums | Mask test per element |
| Strict longest increasing subsequence | Binary search on tails | Fenwick maximum |
| Modular inverses | Fermat per element | Batch inversion |

The first study uses C++ for A and Rust for B. It changes algorithm
and toolchain together. Adjacent sizes use different seeds. On each
schedule the worker executed 720 requests with the same three-triplet
and two-limit design. Each first estimate was checked against a fresh
set of three votes per local deadline. Repeated schedules reuse inputs.

| Schedule | Within 30% | Correct unanimous limits | Missed TLE | False TLE | Split | Stable orders correct | Ratios within 1.3× | Metered CPU / native | HTTP elapsed ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CPU 1 first | 9/48 | 49/85 | 36 | 0 | 11 | 22/22 | 12/24 | 3.30× | 1.65× |
| CPU 3 | 16/48 | 49/85 | 36 | 0 | 11 | 23/23 | 13/24 | 3.00× | 1.60× |
| CPU 1 repeat | 13/48 | 49/87 | 38 | 0 | 9 | 22/22 | 12/24 | 3.25× | 1.68× |

Order is stable only for disjoint native ranges. The ratio test uses
the larger of predicted over observed speed ratio and its reciprocal.
All 21 orders that stayed separated across the three schedules matched.
Only 10/24 ratios were within a factor of 1.3 on every schedule. The
smallest LIS input had overlapping native ranges on each schedule.
Its median order disagreed with the prediction on two schedules.
The first schedule reversed the order on the smallest pattern-count
input. Across adjacent sizes, 28/28 pooled stable orders and 22/36
ratios matched.

Per input, divide the range by the median. The median of that statistic
was 0.101% for all nine estimates and 9.50% for the three native medians.
None of the nine predictions changed a decision on the 257 unanimous
schedule-specific limits. The earlier common factor left 26, 23 and 25
errors, compared with optimistic minima of 23, 20 and 23.

### Both algorithms in each language

[The four-way study](solver_matrix.py) adds the [C++ version of B](solver_mirror.cpp)
and [Rust version of A](solver_mirror.rs). Each task uses one fresh
seed for all four sizes. All four programs agree on the small reference
tests and on 24 new full answers. Each program runs once in each
position and each ordered transition between different programs occurs
once across the four sizes per task. Every schedule contains 96
program and input pairs, 1,440 launches and 192 local deadlines.

| Schedule | Within 30% | Correct unanimous limits | Missed TLE | False TLE | Split | Metered CPU / native | HTTP elapsed ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CPU 1 | 25/96 | 98/168 | 69 | 1 | 24 | 3.13× | 1.64× |
| CPU 3 | 28/96 | 104/170 | 64 | 2 | 22 | 3.02× | 1.65× |

| Comparison | Stable orders correct on both CPUs | Ratios within 1.3× on both CPUs |
| --- | ---: | ---: |
| B / A in one language | 41/42 | 18/48 |
| Rust / C++ for the same algorithm | 19/21 | 36/48 |
| Adjacent sizes of one implementation | 66/66 | 48/72 |

The order test pools all twelve native times per program and input.
Ratios use each CPU's own first estimate and native median. On the two
largest pattern-count inputs Rust B took 53–68% of Rust A's median
CPU time. The estimates put B at 79–86% of A. On the largest C++ LIS
input the Fenwick tree took 85–89% of the binary search time. The
estimate was 218–223%. Both CPUs had disjoint native ranges. On the
largest heap merge Rust took 142–159% of the C++ time. The estimate was 76%. The comparison
includes differences in libraries, startup, generated code and
implementation details.

The median relative range was 0.076% across the six estimates and 3.50%
across the two native medians. All six estimates agreed on each of the
338 unanimous local deadlines. The factor from 48 older inputs left
51 and 49 errors. Even factors chosen separately in hindsight leave at
least 45 and 48. All local scores use the EPYC 7B12 clock. The frozen
model targets the Milan reference. Counting these votes as additional
Milan trials would mix different targets.

### Existing solvers on identical inputs

[This crossover](languages_replay.py) takes all four development
problems with both CPP20 and RUST2024 submissions. On each of their 78
distinct inputs, run **both original executables**, preserving the
input and expected answer. This yields 78 original pairs and 78 new
combinations of familiar binaries and inputs. Only the original pairs
have independent Milan clock readings. They contributed to calibration.
A pair here means one executable and one input.

The input hash fixes the order. Alternate which language is first at
registration. In six rounds per input, reverse the solver order each
round. Rounds two and five use explicit measurement and the others use
native execution. Each mode and solver has the same mean position. CPU 3
reverses the within-round order on CPU 1. All 1,872 executions had the
correct verdict and exact output. Use only the first ordinary estimate
per pair and CPU. A second measurement checks repeatability.

| Problem | Stable orders correct across both CPUs | Ratios within 1.3× on both CPUs |
| --- | ---: | ---: |
| coins | 21/21 | 1/23 |
| lcs | 21/21 | 20/23 |
| money | 12/12 | 16/16 |
| rice | 11/11 | 16/16 |
| Ordinary, all four | 65/65 | 53/78 |
| Work only, all four | 44/65 | 44/78 |

Stable means that all eight local native readings of one solver
are lower than all eight of the other. Each CPU on its own had 70
separated pairs of ranges. The symmetric ratio check uses the
four-run medians on that CPU and includes inputs with overlapping
ranges. On coins, the median Rust / C++ time ratio was 0.528 and
0.518 locally, compared with an estimated 0.347 on both CPUs.
Implementations differ. These comparisons cannot isolate the
effect of a language.

| Schedule | Original within 30%, Milan | Original within 30%, local | Recombined within 30%, local | Metered / native CPU | HTTP elapsed ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPU 1 | 76/78 | 40/78 | 32/78 | 3.61× | 3.10× |
| CPU 3 | 76/78 | 36/78 | 27/78 | 3.64× | 3.12× |

For the original coins pairs, median local / Milan times were 1.09×
on both CPUs for 15 C++ inputs, and 1.83× on both for eight different
Rust inputs. A single multiplier leaves the estimated ratios unchanged.
Even choosing the best multiplier in hindsight separately on each CPU
puts at most 117 and 121 of 156 individual local estimates within 20%.
Allowing a separate multiplier per input, shared across its two
solvers, still puts both solvers within 20% for at most 65 and 70
of 78 inputs. Neither adjustment is applied.

The median range divided by the median was 0.033% across four estimates
per pair and 2.94% across the two local native medians. Cost ratios
divide sums of per-pair medians. These runs add no deadline votes.

### Earlier transport and startup controls

The following studies used the calibration client. [The Rust startup
control](startup.py) blocks three programs on stdin. Before input the
unpadded client differed from v14 by +4,974, +4,984 and +4,854 instructions.
Post-input counts matched across all six observations per program,
including a path-length change of 24 bytes.

[The HTTP/SSE capture](http128.json.gz) covers 28 C++ and four Rust
programs, each run embedded and forwarded with and without a work clock.
All outputs matched. In each clock setting 21/32 separately executed pairs
had identical reports. The maximum estimate differences were 1.14%
without the clock and 1.03% with it. A separate [loopback
comparison](forwarded.json.gz) checks both sides of each *same* execution.
All 67 canonical work objects and all 34 execution envelopes matched.
The worker completed exactly at 851,979 work units and stopped a busy loop
at an observed 290,816 with budget 50,000. Polling can overshoot.
[The response tests](test_runs.py) reject the latter as incomplete.
The servers ran inside a network-disabled container with local loopback.
Independent network failures are outside this check.

## Replay

The first command below gives the current comparison. Use NumPy with
Python 3.11 or newer. These commands replay observations without running
the registered guest programs.

```bash
export OPENBLAS_NUM_THREADS=1
python3 -B -m experiments.locality --brief
python3 -B -m experiments.locality
python3 -B -m experiments.locality --nested-problems
python3 -B -m experiments.locality.refit_check --nested-problems
python3 -B -m experiments.locality.revision --compare experiments/locality/matched.json.gz
python3 -B -m experiments.locality.revision --baseline
python3 -B -m experiments.locality.cross_cpu
python3 -B -m experiments.locality.transfer_limits
python3 -B -m experiments.locality.limit_stability
python3 -B -m experiments.locality.limit_stability --additional
python3 -B -m experiments.locality.transfer envelope_holdout
python3 -B -m experiments.locality.transfer worker_holdout
python3 -B -m experiments.locality.transfer margin_holdout
python3 -B -m experiments.locality.transfer deadline_holdout
python3 -B -m experiments.locality.size_transfer
python3 -B -m experiments.locality.mixed_transfer
python3 -B -m experiments.locality.rome
python3 -B -m experiments.locality.working_set
python3 -B -m experiments.locality.parallel
python3 -B -m experiments.locality.stability
python3 -B -m experiments.locality.peer
python3 -B -m experiments.locality.orders
python3 -B -m experiments.locality.stream
python3 -B -m experiments.locality.bulk
python3 -B -m experiments.locality.rep_entries
python3 -B -m experiments.locality.toolchains
python3 -B -m experiments.locality.invocation
python3 -S -B -m experiments.locality.triplets
python3 -B -m experiments.locality.long_worker
python3 -B -m experiments.locality.transfer_replay
python3 -B -m experiments.locality.cutoff_replay
python3 -B -m experiments.locality.cutoff_replay --recombined
python3 -B -m experiments.locality.crossover_replay
python3 -B -m experiments.locality.native_clocks
python3 -B -m experiments.locality.solver_pairs
python3 -B -m experiments.locality.languages_replay
python3 -B -m experiments.locality.solver_matrix
python3 -B -m experiments.locality.long_worker --archive experiments/locality/long-repeat.json.gz
python3 -B experiments/locality/cost.py --archive experiments/locality/revised-cost.json.gz
python3 -B experiments/locality/cost.py --archive experiments/locality/expanded-cost.json.gz
python3 -B experiments/locality/cost.py --archive experiments/locality/expanded-plain.json.gz
python3 -B experiments/locality/cost.py --archive experiments/locality/clock-cost.json.gz
python3 -B -m unittest discover -s experiments/locality -p 'test_*.py'
python3 -B experiments/locality/default_model.py --fit | cmp - experiments/locality/model.json
# Original calibration and controls
python3 -B experiments/locality/default_model.py
python3 -B -m experiments.locality.validation
python3 -B -m experiments.locality.dependency_controls
python3 -B -m experiments.locality.footprint --predict
python3 -B -m experiments.locality.chain_forms
python3 -B -m experiments.locality.test_http
python3 -B experiments/locality/analyze.py
python3 -B experiments/locality/repeat.py
python3 -B experiments/locality/cost.py
```

The first fit is reproducible from the measured counters and references.
The tests include failures for overlapping or changed registrations,
truncated capture files, mismatched clients, invalid work clocks,
misplaced optional fields, arithmetic boundaries and nonfinite input.
For the raw protocol see [the three-collector campaign](../../tests/differential_collect.py),
[the shared vectors](../../tests/protocol_vectors.json) and
[the live client checks](../../tests/locality_client.py).

## Recapture

Use Linux x86-64 with the patched DynamoRIO 11.3 release, verified v14
and v15 libraries and the retained benchmark packets. The packet roots
and client binaries are external inputs. The capture scripts execute
the registered test binaries locally. Only use the original, verified
fixtures in a suitable isolated test environment. Set the shell variables
below to the corresponding files, directories and an available CPU.
All output paths must be new.

The [Aonohako checkout](https://github.com/seo-rii/aonohako)
used to read tracked native timing records was at
`ae1322612ad40fa664bdf4edc35f8c041a68d5e7`.
Keep both Git histories locally, including Aonohako
`355813230ed0b1811373726aa9884ba99d304849` and the Durante revisions
named in the registration plans. Some loaders use `git show` with lazy
fetching disabled. Building the control binaries requires GCC and GNU
binutils. The worker collection below also needs the v15 changes in
Aonohako on top of the historical revision.

Set `OLD_V15` to the calibration library and `V15` to the current one.
`EXPANDED` and `LONG` are the wire and request directories.
`TRANSFER` is the worker timing packet for the 216-input panel.
`V12` and `SCALE` each contain `payload.tar.gz`. `RUST` contains
`payload/`, `ops/` and `holdout/`. Each of `COUNTER`, `OBSERVER` and
`PAIRED` contains `reference/ordinary-reference/`. Point `V13_PAYLOAD`
at the unpacked directory containing `plan.json`, `case_manifest.json`,
`freeze.json` and `pilot/`. `SHARED` and `DC` are payload tarballs.
Keep all tool and packet paths absolute.

### Process page settings

Replay the [1,680 launches](page-policy.json.gz) with the first command.
Recapture requires Linux with transparent huge pages already set to
`always` and the registered builds of g++, clang++-16 and rustc. The
collector checks the source, executable, launcher and client hashes.
It changes only its own process setting and restores it on exit.
Keep the launcher and client paths fixed for the whole capture. Even
with address randomization disabled, a path length can affect startup.

```sh
python3 -B -m experiments.locality.page_policy
setarch -R python3 -B -m experiments.locality.page_policy --capture \
  --cpu "$CPU" --client "$V15" --drrun "$DRRUN" --archive "$OUT/page-policy.json.gz"
```

### Current client and matched calibration client

Run the following from the Durante root. Use the same logical CPU for
both clients within each panel. The checked-in captures used CPU 0 for
native and the second deadline study, 2 for fresh and refine, 1 for atlas
and parallel, and 3 for the remaining validation inputs.

```bash
export OPENBLAS_NUM_THREADS=1
base=experiments/locality
fixed=(setarch -R python3 -B)
roots=(--aonohako "$AONOHAKO" --transfer "$V12" --scale "$SCALE" --rust "$RUST"
       --counter "$COUNTER" --observer "$OBSERVER" --paired "$PAIRED")
for name in matched revision
do
    mkdir "$name"
    client="$V15"
    original=()
    if [[ $name == matched ]]
    then
        client="$OLD_V15"
        original=(--baseline)
    fi
    panel=("$base/native_panel.py" --drrun "$DRRUN" --client "$client")
    "${fixed[@]}" "${panel[@]}" --cpu 0 --expanded "$EXPANDED" --long "$LONG" \
        --transfer "$TRANSFER" --aonohako "$AONOHAKO" --output "$name/native.jsonl"
    "${fixed[@]}" "${panel[@]}" --cpu 2 --panels fresh --fresh "$TAIL" --output "$name/fresh.jsonl"
    "${fixed[@]}" "${panel[@]}" --cpu 1 --panels atlas --atlas "$ATLAS" --output "$name/atlas.jsonl"
    "${fixed[@]}" "${panel[@]}" --cpu 2 --panels refine --refine "$REFINE" --output "$name/refine.jsonl"
    "${fixed[@]}" -m experiments.locality.revision --capture "${original[@]}" \
        --cpu 3 --client "$client" --drrun "$DRRUN" --v14 "$V14" --payload "$V13_PAYLOAD" \
        "${roots[@]}" --panels "$name" --archive "$name.json.gz"
done
python3 -B -m experiments.locality.revision --archive revision.json.gz --compare matched.json.gz

# Only fresh, refine and validation are repeated in the CPU comparison.
mkdir repeat-cpu
cp revision/{native,atlas}.jsonl repeat-cpu/
"${fixed[@]}" "${panel[@]}" --cpu 5 --panels fresh --fresh "$TAIL" --output repeat-cpu/fresh.jsonl
"${fixed[@]}" "${panel[@]}" --cpu 5 --panels refine --refine "$REFINE" --output repeat-cpu/refine.jsonl
"${fixed[@]}" -m experiments.locality.revision --capture --cpu 6 --client "$V15" \
    --drrun "$DRRUN" --v14 "$V14" --payload "$V13_PAYLOAD" "${roots[@]}" \
    --panels repeat-cpu --archive repeat-cpu/revision.json.gz
python3 -B -m experiments.locality.cross_cpu --first revision.json.gz \
    --pack repeat-cpu/revision.json.gz --archive cross-cpu.json.gz

tools=(--drrun "$DRRUN" --v14 "$V14" --client "$V15")
"${fixed[@]}" -m experiments.locality.transfer_limits --capture "${tools[@]}" --cpu 0 \
    --aonohako "$AONOHAKO" --shared "$SHARED" --dc "$DC" --archive transfer-limits.json.gz
# FIRST_SEEDS is the first v15 client for these four seeds (dcb0d79).
"${fixed[@]}" "$base/startup.py" "${tools[@]}" --cpu 4 --corpus-base "$FIRST_SEEDS" \
    --aonohako "$AONOHAKO" --output corpus-startup.json.gz
"${fixed[@]}" "$base/cost.py" --capture "${tools[@]}" --cpu 0 --fresh "$TAIL" \
    --atlas "$ATLAS" --archive revised-cost.json.gz
"${fixed[@]}" "$base/cost.py" --capture "${tools[@]}" --cpu 3 --aonohako "$AONOHAKO" \
    --expanded "$EXPANDED" --archive expanded-cost.json.gz
"${fixed[@]}" "$base/cost.py" --capture "${tools[@]}" --cpu 0 --aonohako "$AONOHAKO" \
    --expanded "$EXPANDED" --no-clock --archive expanded-plain.json.gz
"${fixed[@]}" "$base/cost.py" --capture "${tools[@]}" --cpu 2 --aonohako "$AONOHAKO" \
    --expanded "$EXPANDED" --both-clocks --archive clock-cost.json.gz
```

For parallel collection of the validation inputs, omit `--panels` in
`revision --capture` and save an intermediate archive. Combine it with
the four JSONL files using `--combine intermediate.json.gz --panels DIR`
and a new `--archive`. Keep `--baseline` for both steps on the old client.

### Additional inputs and processors

Use `LONG_NATIVE` and `BLIND` for the two separate size-study request
directories, `MIXED` for the corrected `v2/ordinary-reference` packet,
`FOOTPRINT_BINS` for the working-set payload binaries and `ROME` for the
historical image and reference packet. [The Rome rebuild](rebuild_rome.sh)
uses Bubblewrap and a local bundle. Use a full Aonohako history for
the Milan and Sapphire Rapids join. The first-read comparison consumes
the checked-in size and mixed transfer registrations.

```bash
"${fixed[@]}" -m experiments.locality.size_transfer --capture "${tools[@]}" --cpu 7 \
    --aonohako "$AONOHAKO" --long "$LONG_NATIVE" --blind "$BLIND" --archive size-transfer.json.gz
"${fixed[@]}" -m experiments.locality.mixed_transfer --capture "${tools[@]}" --cpu 5 \
    --mixed "$MIXED" --archive mixed-transfer.json.gz
"${fixed[@]}" -m experiments.locality.startup "${tools[@]}" --cpu 3 \
    --long "$LONG_NATIVE" --blind "$BLIND" --mixed "$MIXED" --output transfer-startup.json.gz
"${fixed[@]}" -m experiments.locality.working_set --capture "${tools[@]}" --cpu 5 \
    --binaries "$FOOTPRINT_BINS" --archive working-set.json.gz
python3 -B -m experiments.locality.sapphire --aonohako "$AONOHAKO" --archive sapphire.json.gz
bash "$base/rebuild_rome.sh" "$AONOHAKO" "$ROME" rome-bins
"${fixed[@]}" -m experiments.locality.rome --capture "${tools[@]}" --cpu 5 \
    --aonohako "$AONOHAKO" --reference "$ROME" --binaries "$PWD/rome-bins" --archive rome.json.gz
```

### Transfer and actual deadlines

Keep `LIBDIR` pointed at the older Debian static libraries described
under the paired studies below. The transfer command checks the native
records before it runs the metered binaries. Use `--verify-references`
in place of `--capture` to check just the native records. For replay,
omit both switches and use the checked-in archive. The output files
below go in the working directory.

```bash
for study in query_order division contest_transfer divide_controls native_holdout \
             contest_holdout component_holdout paired_limits named_inputs \
             deadline_holdout margin_holdout worker_holdout envelope_holdout alternative_holdout corpus_transfer
do
    inputs=()
    case "$study" in
        component_holdout|paired_limits|named_inputs|deadline_holdout|margin_holdout|worker_holdout|envelope_holdout|corpus_transfer)
            inputs+=(--sources "$AONOHAKO") ;;
    esac
    case "$study" in
        contest_transfer|paired_limits|native_holdout|contest_holdout|alternative_holdout|deadline_holdout|margin_holdout|worker_holdout|envelope_holdout)
            inputs+=(--libdir "$LIBDIR") ;;
    esac
    "${fixed[@]}" -m experiments.locality.transfer "$study" --capture "${tools[@]}" \
        --cpu "$CPU" "${inputs[@]}" --archive "${study//_/-}.json.gz"
done
```

The two deadline sets contain 66 and 165 executable and stdin pairs.
Each set uses two fixed layouts followed by three runs with ordinary
address randomization. Keep the five archives in execution order.
The first capture uses the same layout as the transfer panels.

```bash
for set in original additional
do
    options=(--aonohako "$AONOHAKO" --cpu "$CPU")
    if [[ $set == original ]]
    then
        options+=(--payload "$V13_PAYLOAD" --shared "$SHARED" --dc "$DC")
        panel=()
        archive=limit-stability.json.gz
    else
        options+=(--libdir "$LIBDIR")
        panel=(--additional)
        archive=additional-stability.json.gz
    fi
    archives=()
    for run in fixed1 fixed2 aslr1 aslr2 aslr3
    do
        prefix=(python3 -B)
        if [[ $run == fixed* ]]
        then
            prefix=("${fixed[@]}")
        fi
        file="$set-$run.json.gz"
        "${prefix[@]}" -m experiments.locality.limit_stability "${panel[@]}" --capture \
            "${tools[@]}" "${options[@]}" --archive "$file"
        archives+=("$file")
    done
    python3 -B -m experiments.locality.limit_stability "${panel[@]}" --pack "${archives[@]}" --archive "$archive"
    "${fixed[@]}" -m experiments.locality.limit_stability "${panel[@]}" --capture-host \
        --drrun "$DRRUN" --v14 "$V14" --client "$HOST_V15" "${options[@]}" --archive "host-$archive"
done
```

`HOST_V15` is the separately identified GCC 12 build. Its fixed-layout
records are only for checking compiler equivalence. Each build uses the
ordinary meter. Only the GCC 14 worker contributes to the repeat counts.

The current run reuses compiled guests for all 12 captures through [one registered packet file](worker_inputs.py).
Prepare it once from the same sources. The file contains executable
bytes, stdin and correct output. Use a private working directory and
keep this file out of the checkout.

```bash
umask 077
python3 -B -m experiments.locality.worker_inputs --prepare "$REQUESTS" \
    --aonohako "$AONOHAKO" --libdir "$LIBDIR" --payload "$V13_PAYLOAD" \
    --shared "$SHARED" --dc "$DC"
```

For both sets replace the entire `options` array before `archives=()`
with `options=(--packets "$REQUESTS" --cpu "$CPU")`. Each invocation
checks the full ordered request hash before execution. It also checks
the selected executable, input and answer digests and verifies the
complete sequence again at the end. The worker's expected output can
differ from the stdout required for a deliberately wrong solver.

### Varying the sampling start

Set `PREVIOUS` to the GCC 14 worker client from
`dcb0d791eaad54bb26103b129347295284887e8b`. Use the same engine,
CPU, packet bytes and frozen prices for each client. The second
command builds the rotating-input controls with the assembler.

```bash
"${fixed[@]}" -m experiments.locality.phase_stability --capture --cpu "$CPU" \
    --packets "$REQUESTS" --drrun "$DRRUN" --client "$V15" --before "$PREVIOUS" \
    --archive phase-stability.json.gz
"${fixed[@]}" -m experiments.locality.phase_rotation --capture --cpu "$CPU" \
    --drrun "$DRRUN" --client "$V15" --before "$PREVIOUS" --archive phase-rotation.json.gz
```

### Paired native boots and loop controls

Use the tools and roots arrays above. `FIRST`, `FOLLOWUP` and `PEER`
point to the original expanded, follow-up and repeat GCE acquisitions.
`BEFORE_STEP` is the client at `b03b1003d35f15f5a5944af9ea17d8e338eaed61`.
The stride control builds two static binaries locally and verifies both
hashes. The startup studies require Linux procfs access to the blocked
child. Each output archive must be new.

```bash
"${fixed[@]}" -m experiments.locality.peer --capture "${tools[@]}" --cpu 5 \
    --expanded "$FIRST" --followup "$FOLLOWUP" --peer "$PEER" --archive peer.json.gz
python3 -B -m experiments.locality.peer --standalone-from "$AONOHAKO" --archive standalone21.json.gz
"${fixed[@]}" -m experiments.locality.stream --capture --cpu 5 --drrun "$DRRUN" \
    --before "$BEFORE_STEP" --client "$V15" --archive stream.json.gz
"${fixed[@]}" -m experiments.locality.bulk --capture --cpu 5 "${tools[@]}" --archive bulk.json.gz
"${fixed[@]}" -m experiments.locality.rep_entries --capture --cpu 5 "${tools[@]}" --archive rep_entries.json.gz
"${fixed[@]}" -m experiments.locality.startup "${tools[@]}" --cpu 5 --expanded "$EXPANDED" \
    --aonohako "$AONOHAKO" --output clock-startup.json.gz
"${fixed[@]}" -m experiments.locality.startup "${tools[@]}" --cpu 5 --expanded "$EXPANDED" \
    --atlas "$ATLAS" --transfer "$TRANSFER" --calibration "$OLD_V15" --aonohako "$AONOHAKO" \
    --rust "$RUST" --counter "$COUNTER" --observer "$OBSERVER" --paired "$PAIRED" \
    --output revision-startup.json.gz
```

The other assembly studies record a native time and compare two
clients at all six launch orders. Keep the prior clients in directories
named for their full source hashes under `PRIOR`. Each subdirectory
contains its worker library in `lib/libdurante.so`. Use the hashes in
the captures to check builds. Use old clients only to replay trusted
controls. The current scalar callback checks also guard against a
compiler introducing vector-register writes into small array copies.

```bash
python3 -B - <<'PY' > control-revisions.txt
from experiments.locality import __main__ as study, revision
for panel, _ in study.LOCAL_CONTROLS:
    previous = revision.read(panel.ARCHIVE)["meta"]["before_source"]
    print(panel.__name__, previous, panel.ARCHIVE.name)
PY
while read -r module rev archive
do
    "${fixed[@]}" -m "$module" --capture --cpu "$CPU" \
        --before "$PRIOR/$rev/lib/libdurante.so" --client "$V15" --drrun "$DRRUN" \
        --archive "$archive"
done < control-revisions.txt
```

The [implementation comparison](orders.py) can recheck all 336 native
readings directly from the four original studies in `../capacity_misses/`.
Use a full checkout, or supply their root with `--capacity`, including
`aonohako_shortest_paths/prepare.py`. Recapture rebuilds the solvers
with Debian G++ 12.2.0 and checks the original ELF and stdin digests
before executing each case. For the registered static libraries, point
`LIBDIR` to the extracted `usr/lib/x86_64-linux-gnu` of Debian amd64
`libc6-dev 2.36-9+deb12u14`. The package SHA-256 is
`0218fc2befcd784c1b0c6292c0a137ce89fad054efaa579ad083bee0f2c01aae`.
Using u15 changed all twelve binaries despite identical compiler flags.

```bash
python3 -B -m experiments.locality.orders --verify-references
"${fixed[@]}" -m experiments.locality.orders --capture "${tools[@]}" --cpu 4 \
    --libdir "$LIBDIR" --archive orders.json.gz
```

### Local worker with longer inputs

[capture_long.sh](capture_long.sh) builds the two guest binaries and the
v15 Aonohako server. It runs each schedule in a fresh read-only Docker
container with networking disabled, one logical CPU, a 2 GiB memory
limit and private tmpfs directories. The HTTP client uses container
loopback. Use a local Debian-compatible worker image with the helper
sandbox, a complete matching installation directory at `INSTALL`, a
local Go toolchain and module cache, and a new output directory.
The recorded runs used G++ 12.2.0, Rust 1.94.0, Go 1.26.11 and Debian
Python 3.11. The script mounts that interpreter and its standard library
read-only from the host. Keep the two new archives together for comparison.

```bash
bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" 0 worker-pair
# The CPU 1 pair uses the same two names under a separate output directory.
bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" 1 worker-pair-1
python3 -B -m experiments.locality.long_worker --archive worker-pair/long-worker.json.gz
# On the host, repeat small and larger calls to the exact binaries built above
setarch -R python3 -B -m experiments.locality.invocation --capture --cpu 1 \
    --drrun "$DRRUN" --v14 "$V14" --client "$V15" --binaries worker-pair \
    --worker worker-pair/long-worker.json.gz --archive invocation.json.gz
python3 -B -m experiments.locality.invocation --archive invocation.json.gz \
    --worker worker-pair/long-worker.json.gz
# Requires GCC, GFortran and Free Pascal as well as Go
bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" 7 toolchains --toolchains
python3 -B -m experiments.locality.toolchains --archive toolchains/toolchains.json.gz
```

### Replaying the registered requests through the worker

Use the [same worker setup](#local-worker-with-longer-inputs) and
the 391 packets prepared [above](#transfer-and-actual-deadlines).
The original native labels and the direct-run observations come
from this study directory. `--repeat` adds a stability comparison.
Only the first worker capture enters the single-run scores.

```bash
for n in 1 2 3
do
    bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
        "registered-$n" --registered "$REQUESTS"
done
python3 -B -m experiments.locality.worker_replay \
    --archive registered-1/worker-replay.json.gz \
    --repeat registered-2/worker-replay.json.gz --repeat registered-3/worker-replay.json.gz
```

For the complete Atlas registration select a new private file
`ATLAS_REQUESTS`. Keep its generated `.reference` file alongside it.
The original 12 manifests, request wires, native journals and four
boot records are required to reconstruct the capture.
Replaying the checked-in archive alone needs none of those inputs.

```bash
python3 -B -m experiments.locality.atlas_receipts --atlas "$ATLAS"
python3 -B -m experiments.locality.atlas_inputs --prepare "$ATLAS_REQUESTS" \
    --atlas "$ATLAS" --transfer "$TRANSFER"
bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
    atlas-worker --atlas "$ATLAS_REQUESTS"
python3 -B -m experiments.locality.atlas_replay --archive atlas-worker/atlas-replay.json.gz
```

### Transfer, deadline and implementation replays

Replay the 27 combinations with [native timing records](anchor_reference.py). The preparation step rebuilds the binaries, checks
their input and output hashes and reconstructs the original reference
requests. Keep the generated `.reference` beside the requests. Use
fresh output directories for repeats.

```bash
python3 -B -m experiments.locality.anchor_replay --prepare "$PWD/anchor.jsonl.gz" \
    --sources "$AONOHAKO" --libdir "$LIBDIR"
bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
    anchor-worker --anchor "$PWD/anchor.jsonl.gz"
python3 -B -m experiments.locality.anchor_replay --archive anchor-worker/anchor-replay.json.gz
```

For the four connectivity pairs, specify a fresh private output path in
`SNAPSHOT_REQUESTS`. Keep the generated `.reference` file next to it.
The historical static libraries must reproduce the registered binary.

```bash
python3 -B -m experiments.locality.snapshot_replay --prepare "$SNAPSHOT_REQUESTS" \
    --sources "$AONOHAKO" --libdir "$LIBDIR"
bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
    snapshot-worker --snapshot "$SNAPSHOT_REQUESTS"
python3 -B -m experiments.locality.snapshot_replay --archive snapshot-worker/snapshot-replay.json.gz
```

To exercise the alternate judge answer, reproduce the eight changed
requests from the two original payloads. Repeat with new output paths
to measure run-to-run variation.

```bash
python3 -B -m experiments.locality.oracle_replay --prepare "$ORACLE_REQUESTS" \
    --sources "$AONOHAKO" --shared "$SHARED" --dc "$DC"
bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
    oracle-worker --oracle "$ORACLE_REQUESTS"
python3 -B -m experiments.locality.oracle_replay --archive oracle-worker/oracle-replay.json.gz
```

For the two programs that exit with code 1, use another fresh path.
The registration checks the historical 96 ms requests and all 36 native
replies. The worker receives a separate 20 s allowance.

```bash
python3 -B -m experiments.locality.nonzero_replay --prepare "$NONZERO_REQUESTS" \
    --sources "$AONOHAKO" --libdir "$LIBDIR"
bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
    nonzero-worker --nonzero "$NONZERO_REQUESTS"
python3 -B -m experiments.locality.nonzero_replay --archive nonzero-worker/nonzero-replay.json.gz
```

The [transfer packets](transfer_replay.py) contain 239 pairs. Keep the
generated `.reference` file next to the requests. The local crossover
and clock studies select the final 187. The latter also runs the pinned
guests directly on the host using the C timer and `setarch`.

```bash
python3 -B -m experiments.locality.transfer_replay --prepare "$TRANSFER_REQUESTS" \
    --sources "$AONOHAKO" --libdir "$LIBDIR"
for arm in transfer crossover native-clocks
do
    bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
        "worker-$arm" "--$arm" "$TRANSFER_REQUESTS"
done
```

For [the two later deadline sets](cutoff_replay.py), keep the matching
registration, direct replay and three worker captures separate.

```bash
for arm in cutoff recombined
do
    options=(--sources "$AONOHAKO" --libdir "$LIBDIR")
    flags=()
    if [[ $arm == recombined ]]; then flags+=(--recombined); fi
    requests="$PWD/$arm.jsonl.gz"
    python3 -B -m experiments.locality.cutoff_replay "${flags[@]}" "${options[@]}" --prepare "$requests"
    "${fixed[@]}" -m experiments.locality.cutoff_replay "${flags[@]}" "${options[@]}" \
        --capture "${tools[@]}" --cpu "$CPU" --direct "$arm-direct.json.gz"
    for n in 1 2 3
    do
        bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
            "$arm-$n" "--$arm" "$requests"
    done
    python3 -B -m experiments.locality.cutoff_replay "${flags[@]}" --direct "$arm-direct.json.gz" \
        --archive "$arm-1/$arm-replay.json.gz" --repeat "$arm-2/$arm-replay.json.gz" \
        --repeat "$arm-3/$arm-replay.json.gz"
done
```

To replay the closest limits, use the original requests and the cutoff
packets from the preceding loop. The study checks both request orders.

```bash
python3 -B -m experiments.locality.close_replay --prepare "$PWD/close.jsonl.gz" \
    --requests "$REQUESTS" --cutoff "$PWD/cutoff.jsonl.gz"
bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
    close-worker --close "$PWD/close.jsonl.gz"
python3 -B -m experiments.locality.close_replay --archive close-worker/close-replay.json.gz
```

The two implementation studies build only the supplied sources with
G++ 12.2.0 and rustc 1.94.0. The two studies have different seeds and
request hashes. Compilation, small reference checks and full-output
comparisons precede capture. Pass the same requests to recheck even
the derived deadline bodies of a new archive.

```bash
for arm in solver-pairs solver-matrix
do
    requests="$PWD/$arm.jsonl.gz"
    module="experiments.locality.${arm//-/_}"
    python3 -B -m "$module" --prepare "$requests"
    bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$CPU" \
        "worker-$arm" "--$arm" "$requests"
    python3 -B -m "$module" --requests "$requests" --archive "worker-$arm/$arm-replay.json.gz"
done
```

For the four shared problems, reuse both archived binaries with each
archived input and answer. The offline report above checks the installed
captures. These commands create new captures and score them separately.

```bash
requests="$PWD/languages.jsonl.gz"
python3 -B -m experiments.locality.languages_replay --prepare "$requests" \
    --expanded "$EXPANDED" --long "$LONG" --transfer "$TRANSFER/gce/native-transfer.requests.tar"
for order in forward reverse
do
    cpu=1
    if [[ $order == reverse ]]; then cpu=3; fi
    bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$cpu" \
        "worker-languages-$order" "--languages-$order" "$requests"
    python3 -B -m experiments.locality.languages_replay --requests "$requests" \
        --archive "worker-languages-$order/languages-replay.json.gz"
done
```

### Aonohako reference collections

[Triplet scoring](triplets.py) reads complete `dataset.json` files from
Aonohako's `durante-reference collect`. Use the v15 worker and reference
binary with the same installation and resource settings. See Aonohako's
`docs/durante-reference.md` for the embedded helper configuration. Keep
the default dispatch and host CPUID, set the measurement families to
`cpp,native`, and leave latency and operand counting off. Use new private
directories. The example assumes the raw resource policy permits 60 s
CPU, 90 s wall and 512 MiB.

```bash
common=(--repetitions 3 --metered-cpu-ms 60000 --metered-wall-ms 90000)
"$REFERENCE_TOOL" collect "${common[@]}" --language CPP20 --output "$OUT/cpp"
"$REFERENCE_TOOL" collect "${common[@]}" --language RUST2024 --output "$OUT/rust"
"$REFERENCE_TOOL" collect "${common[@]}" --language RUST2024 --corpus-id rust-long-reference-v1 \
    --output "$OUT/rust-long"
```

Then run the following on the host from the Durante checkout. Scoring
a single result file or replaying the archived collections uses only
Python's standard library and does not run the reference programs.

```sh
python3 -S -B -m experiments.locality.triplets "$OUT/cpp/dataset.json"
python3 -S -B -m experiments.locality.triplets
```

The three registration digests cover the full built-in CPP20, Rust
and long Rust corpora. Each digest is over sorted tuples of workload ID,
scale, split and the source, stdin and expected output hashes. The
collector builds one binary per workload. Every repetition for every
scale must report the same build for that workload. A smoke, partial or
mixed collection is ineligible. Each full collection independently
covers 15 input cases, six labeled train and nine labeled validation.
None enters the fit of our frozen prices. The two Rust collections share
sources. Across the three collections there are ten source texts and
35 distinct stdin hashes.

### Parallel inputs and repeats

```bash
panel=("$base/native_panel.py" --drrun "$DRRUN" --client "$V15")
"${fixed[@]}" "${panel[@]}" --cpu 1 --panels parallel --parallel "$PARALLEL" --output parallel64.jsonl
mkdir repeat
for i in 2 3 4 5 aslr
do
    prefix=("${fixed[@]}")
    if [[ $i == aslr ]]
    then
        prefix=(python3 -B)
    fi
    "${prefix[@]}" "${panel[@]}" --cpu 2 --panels fresh --fresh "$TAIL" --output "repeat/fresh-$i.jsonl"
    "${prefix[@]}" "${panel[@]}" --cpu 1 --panels parallel --parallel "$PARALLEL" --output "repeat/parallel-$i.jsonl"
done
python3 -B -m experiments.locality.stability --pack repeat --archive stability.json.gz
```

The repeat comparison uses the first measurements in the study directory
(`revision.json.gz` and `parallel64.jsonl`) and requires the same host,
CPU and engine. To study a new first measurement use a separate copy of
the study containing the corresponding first measurements.

### Original fit and historical evaluations

These commands use the calibration client. Set `CPU` to a suitable
logical CPU. The last four panels above only replace counts during
evaluation. No new labels or timing measurements enter the frozen prices.

```bash
export OPENBLAS_NUM_THREADS=1
cd /path/to/durante
base=experiments/locality
tools=(--drrun "$DRRUN" --v14 "$V14" --client "$OLD_V15" --cpu "$CPU")
fixed=(setarch -R python3 -B)
panel=("$base/native_panel.py" "${tools[@]}")
"${fixed[@]}" "${panel[@]}" --expanded "$EXPANDED" --long "$LONG" \
    --transfer "$TRANSFER" --aonohako "$AONOHAKO" --output native216.jsonl
"${fixed[@]}" "${panel[@]}" --panels fresh --fresh "$TAIL" --output fresh128.jsonl
"${fixed[@]}" "${panel[@]}" --panels atlas --atlas "$ATLAS" --output atlas512.jsonl
"${fixed[@]}" "${panel[@]}" --panels refine --refine "$REFINE" --output refine128.jsonl
python3 -B "${panel[@]}" --panels fresh --fresh "$TAIL" --output aslr128.jsonl
for i in 2 3 4 5
do
    order=()
    if ((i % 2 == 0))
    then
        order=(--reverse)
    fi
    "${fixed[@]}" "${panel[@]}" --panels fresh --fresh "$TAIL" \
        --output "fresh-$i.jsonl" "${order[@]}"
done
python3 -B "$base/repeat.py" --first fresh128.jsonl --more fresh-{2,3,4,5}.jsonl \
    --archive repeats.json.gz
"${fixed[@]}" "$base/cost.py" --capture "${tools[@]}" --fresh "$TAIL" \
    --atlas "$ATLAS" --archive cost.json.gz
"${fixed[@]}" "$base/startup.py" "${tools[@]}" --atlas "$ATLAS" --output startup.json
"${fixed[@]}" "$base/benchmark.py" --successors "$LOCALITY_TAR" "$CHAIN_TAR" \
    --drrun "$DRRUN" --v14 "$V14" --v15 "$OLD_V15" --cpu "$CPU" --short \
    --repeats 7 --output results.json
"${fixed[@]}" "$base/benchmark.py" --successors "$LOCALITY_TAR" "$CHAIN_TAR" \
    --drrun "$DRRUN" --v14 "$V14" --v15 "$OLD_V15" --cpu "$CPU" --short \
    --repeats 7 --no-clock --output no-clock.json
gzip -n no-clock.json
"${fixed[@]}" -m experiments.locality.footprint --capture "${tools[@]}" --archive footprint.json.gz
"${fixed[@]}" -m experiments.locality.chain_forms --capture --drrun "$DRRUN" \
    --client "$OLD_V15" --cpu "$CPU" --archive chain_forms.json.gz
"${fixed[@]}" -m experiments.locality.dependency_controls --capture "${tools[@]}" \
    --archive dependency.json.gz --timeout 900
"${fixed[@]}" -m experiments.locality.independent "${tools[@]}" \
    --aonohako "$AONOHAKO" --transfer "$V12" --scale "$SCALE" --rust "$RUST" \
    --counter "$COUNTER" --observer "$OBSERVER" --paired "$PAIRED" --output independent105.jsonl
"${fixed[@]}" -m experiments.locality.boundary_panel "${tools[@]}" \
    --aonohako "$AONOHAKO" --payload "$V13_PAYLOAD" --independent independent105.jsonl \
    --output limits6.jsonl
"${fixed[@]}" -m experiments.locality.contest --capture "${tools[@]}" \
    --aonohako "$AONOHAKO" --payload "$V13_PAYLOAD" --archive contest.json.gz
```

Packet manifests, engine hashes and reference registrations constrain the
comparison. Local timing varies with load. Requalify on new inputs and the
intended worker installation before using any model in judging.
