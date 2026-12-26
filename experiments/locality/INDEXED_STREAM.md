# Can the same lookup rule handle a fixed base and a moving index?

## Before timing the two new problems

The [lookup client](GATHER_STORE.md) samples a sequential stream
of keys followed by a table read. GCC also generated loops using a
fixed base plus a changing index scaled by four for the stream. The
[indexed client](https://github.com/seo-rii/durante/commit/2506e48b241f9145f9f002196f33b486cebfdd3c)
recognizes this form. Require distinct registers for the base and
index, the same address as the recorded stream, a stable base and
an observed four-byte step in either direction. Keep the other
checks, sampling, prices, deadlines and worker conversion unchanged.
No problem, compiler, size or input selects a clock.

The [two earlier pairs](READY_WINDOWS.md) are development data.
On permutation placement the extra address form corrected one
pooled submission at 24 ms. No other settled submission changed
on either grid for those four problems. This observation motivated
the following independent comparison.

* [Last events](lastowner.py) gives several keys the same owner.
  Compare tracking positions directly and reducing by key first.
  Draw events uniformly or concentrate most events on a small subset.
* [Shortest spans](shortspan.py) uses positive values. Compare a
  moving window with binary searches on prefix sums, on independent
  values and regularly spaced bursts.

Use GCC and Rust for each implementation. Each of the eight programs
gets four sizes and both input orders, for 64 cases disjoint from
the earlier 2,690. Freeze the [regular requests](trial_owner_span.py)
at 2, 4, 8, 16, 32, 64, 128 and 256 ms, and [additional requests](trial_owner_windows.py)
at 12, 20, 24 and 28 ms for every case. On this second grid repeat
the 256 ms requests solely to measure drift. Keep the grids separate.

Use the [target-ready server](TARGET_READY.md) on CPUs 0 and 2.
Each native recording runs three votes per CPU per request, twice
in separate rounds. This gives 6,144 regular launches and 3,840
additional launches including 768 controls. Each round leaves the
first vote on each CPU for the native baseline and uses the other
votes as the reference. Also check 256 installed measurements.

Compare [both direct clients](trial_indexed_pairs.py) in opposite
orders on CPUs 0 and 2. Each case gets four native runs, ABBA or
BAAB, then four native runs per CPU. Check answers, identities and
order on all 1,536 launches. Report the ratio of total metered CPU
time and reuse the same four readings per client on both grids.

Report the first, second and pooled references. A submission passes
if every reference vote passes on all eight inputs. It times out
if at least one input has unanimous timeouts. Report mixed outcomes
separately. For each grid count false and missed timeouts at both
input and submission level. Check which input caused each predicted
timeout. For evidence of transfer require a corrected settled input
in both rounds with no new consistent errors on either grid. A
submission correction also needs a correct timeout on the same
input for a newly predicted timeout. Keep development results out
of these counts. This experiment cannot enable a judging mode.

## Results on last events and shortest spans

The same late inputs changed the same decisions in both native
rounds. All corrections were on **one of the eight programs**,
`lastowner/gcc-direct`. No other program gained or lost a settled
decision. In particular the result says little about loops that
check array bounds between the key and the table read.

The counts below are missed timeouts on settled decisions in all
four estimates. No arm produced a false timeout or a split decision
in the pooled comparison. The installed worker and the earlier
lookup client had the same error counts here.

| Reference | Unit | Settled | Mixed | Installed | Lookup | Indexed |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Regular | Input and limit | 485 | 27 | 17 | 17 | 15 |
| Regular | Submission and limit | 56 | 8 | 3 | 3 | 2 |
| Additional | Input and limit | 250 | 6 | 20 | 20 | 16 |
| Additional | Submission and limit | 32 | 0 | 9 | 9 | 6 |

The following means are in milliseconds. Each native column uses
the four held-out timings at 256 ms from the regular grid. The two
clients reuse the same four estimates on both grids.

| Events | Keys | Native first | Native repeat | Lookup | Indexed | Corrected input limits (ms) |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 524,288 | Uniform | 10.531 | 9.947 | 7.130 | 11.101 | 8 |
| 2,097,152 | Uniform | 53.015 | 64.782 | 16.935 | 54.888 | 20, 24, 28, 32 |
| 2,097,152 | Popular | 43.690 | 45.951 | 16.960 | 20.205 | 20 |

The larger uniform input accounts for all four corrected submission
limits. The smaller one left the submission unchanged at 8 ms
because another input already exceeded that limit. Counting four
submission limits as four independent programs would exaggerate
the evidence. The larger popular input still misses 24, 28 and 32 ms.

Using the first native recording, estimates within a factor of 1.30
rose from 44 to 46 of 64. The 95th percentile factor fell from 2.576
to 2.236. The worst case still differed by a factor of 3.331 on
`lastowner/rust-direct/2097152/popular`. The two remaining regular
submission errors were the two Rust implementations of last events
at 32 ms. On the additional grid these programs missed five timeouts,
and the Rust prefix search missed one at 24 ms. Either CPU's first
native vote classified every settled submission correctly in the
pooled comparison.

Two repeated 256 ms controls timed out on the popular 524,288-event
input. System CPU time accounted for all 316.907 ms on CPU 0 for
GCC staged and 248.423 of 257.247 ms on CPU 2 for GCC direct. Keep
the votes. The [repeat reader](trial_compute_repeat.py) leaves those
completion times missing. The [drift comparison](trial_window_results.py)
uses 62 complete pairs for this round, with no substitution from the
other grid. All 10,240 server streams were distinct.

Total metered CPU time increased from 26.208 to 26.672 seconds
(+1.77%). The indexed client was faster on 32 of 64 cases. The
ratios on CPUs 0 and 2 were 0.991 and 1.044. This comparison gives
no evidence of a speedup.

## Development checks and replay

On `routing-sum`, the local permutation input at 16 ms and random
permutation input at 24 ms each corrected a pooled input decision.
Only the second changed a pooled submission. No pooled decisions
changed on `links-grid`. Total CPU time increased by 2.39% and 1.56%
respectively. The [full direct comparison](CLIENT_HISTORY.md) uses
the installed library as the baseline for accumulated cost.

From the repository root, replay the checked-in recordings with
`PYTHONPATH=.:tests`. The [report](trial_indexed_results.py) includes
individual changes in both directions, the exact native timeout
inputs, and both CPUs' first native predictions.

```sh
export PYTHONPATH=.:tests
python3 -B -m experiments.locality.trial_indexed_results owner-span
python3 -B -m experiments.locality.trial_indexed_results links-grid
python3 -B -m experiments.locality.trial_indexed_results routing-sum
python3 -B -m experiments.locality.trial_links_worker --owner-span
python3 -B -m unittest experiments.locality.test_trial_indexed_results
```
