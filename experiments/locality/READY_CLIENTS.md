# One client across ten problems

Earlier studies compared successive client revisions on different
groups. Combining their best results would allow the revision to
depend on the problem. This comparison fixes one pair for every
input and asks how much of the gap remains.

## Plan before measuring the full pair

Use every target-ready problem with two native rounds on both grids.
This includes [deletions and square counts](trial_links_grid.py),
[placement and maximum sums](trial_routing_sum.py),
[last owners and shortest spans](trial_owner_span.py),
[membership and graph queries](trial_ids_steps.py) and
[joins and pair counts](trial_join_pairs.py). The earlier reuse
study does not have both grids on this server. The original
[75 problems](CLIENT_HISTORY.md) have a different reference build.
Keep those results separate.

These ten problems are a retrospective check. Several helped
identify missed memory dependencies. Keep the independent results
from each revision's original study separate from this comparison.

* Run the installed v15r1 library and the full
  [experimental client](https://github.com/seo-rii/durante/commit/5f3992c24b0a7f6edaeb78e6b306d46de846f648)
  under the same v15r1 engine. Keep the live clock, ASLR, equal
  library path lengths, original sampling settings and frozen
  worker clock. Verify the libraries and all registered binaries,
  inputs and outputs. Apply the same conversion to every case.
* Use [all five schedules](trial_ready_clients.py) on CPUs 4 and
  6. Reverse case order and exchange ABBA and BAAB on the second
  CPU. Collect four native controls on each side. The 7,680 direct
  launches include 1,280 per library and 5,120 native controls.
  Report child CPU time, the median per-case cost relative to
  native execution, and the sensitivity of the total difference
  to resampling whole problems.
* Compare with the installed worker's reports separately. Use only
  the target-ready server on CPUs 0 and 2 for the native reference.
  The direct native controls measure cost and supply no verdicts.
  Retain each of the four estimates per client. At a given limit
  take the maximum over a submission's inputs at the same repetition
  index. A timeout requires a value strictly above the limit.
* Keep the eight original limits and the four intermediate limits
  separate. Retain timeouts in the native votes. Do not count the
  intermediate grid's 256 ms timing controls as new decisions.
  Pool by input first. A settled submission needs either one input
  with unanimous timeout votes or unanimous passes on every input.
  Two rounds timing out on different inputs can still leave the
  pooled submission unsettled.

Count unanimous misses, false timeouts, split estimates and mixed
native references. Identify gains and regressions that persist in
both rounds. Check whether a newly predicted timeout identifies
a confirmed late input. For the common clock question, also count
the fewest unanimous errors possible after applying one positive
multiplier or any nondecreasing function to all estimates, even
given every settled verdict. Use the [existing lower bound](trial_deadline_conflicts.py)
on the union as well as on each grid. These retrospective bounds
do not change the clock or select new prices.

## Results with one fixed client

The experimental client corrected **32 of 102** unanimous submission
errors. It missed 70 timeouts across the 447 settled decisions.
It still misses more than a third of the settled decisions at the
intermediate limits. Keep native judging enabled.

The [recordings](trial_ready_clients.py) cover 40 builds and 320
input cases. The server returned 51,200 distinct responses with
`wait_rusage` accounting. The original grid contributed 30,720
native responses and 1,280 installed worker responses. The two
intermediate rounds added 19,200 native responses, including
3,840 timing controls. Two of the earlier repeat control durations
for `lastowner` are unavailable. Their timeout votes remain in the
recording. Neither duration enters the direct cost comparison.

| Submission limits | Settled | Mixed | Worker errors | Installed direct errors | Experimental direct errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original eight | 292 | 28 | 24 | 24 | 15 |
| Intermediate four | 155 | 5 | 78 | 78 | 55 |

All settled submission errors were missed timeouts. None of the
four predictions split. Each correction held in both native rounds
and identified at least one confirmed late input in all four runs.
The 32 changes span nine builds of five problems. The 28 remaining
misses on `twostep` and `bucketpairs` alone account for 40% of the
remaining errors. Each grid contains multiple correlated decisions
per build. These totals describe the selected limits.

At the input level, 2,384 original and 1,202 intermediate decisions
settled. The direct clients made 80 and 61 unanimous errors on the
original grid, and 124 and 95 on the intermediate grid. Neither grid
had an input regression between the two direct clients. Compared
with the worker, **both** direct clients missed two additional 2 ms
timeouts on `solidtiles/gcc-rolling/128/runs` and
`unlinking/gcc-records/4096/local`. The installed worker also had
one split estimate on the original grid. Keep the direct baseline
when attributing changes to a client.

### Limits of a shared clock

These minima give the conversion access to the answers and count
an error only if all four estimates are wrong. Each row uses one
conversion across all included problems and deadlines.

| Decisions | Installed direct, multiplier | Experimental, multiplier | Installed direct, nondecreasing | Experimental, nondecreasing |
| --- | ---: | ---: | ---: | ---: |
| Original | 14 | 12 | 4 | 4 |
| Intermediate | 5 | 4 | 2 | 2 |
| Both grids | 20 | 17 | 6 | 6 |

For example, `shortspan/rust-prefix` passed at 28 ms with even its
lowest experimental peak at 23.544384 ms. `batchjoin/rust-direct`
timed out at 32 ms with its highest peak at 16.909538 ms. Raising
the lower peak above 32 ms forces every estimate for the passing
program above 28 ms too. A change in the relative ordering is
needed to resolve such conflicts.

### Duration estimates and CPU cost

Compare the mean of the four first-round native controls per input
with the first estimate on each CPU and keep the larger error factor.
This diagnostic uses the original grid only.

| Clock | Median | 95th percentile | Worst | Within a factor of 1.30 |
| --- | ---: | ---: | ---: | ---: |
| Installed worker | 1.246 | 3.123 | 11.710 | 184 / 320 |
| Installed direct | 1.250 | 3.124 | 11.682 | 183 / 320 |
| Experimental direct | 1.219 | 2.759 | 5.412 | 202 / 320 |

The worst case moved from `recentids/rust-direct/2097152/uniform`
to `twostep/rust-direct/2097152/global`. The direct clients used
129.592 and 130.673 seconds of child CPU time. The experimental
client used **0.83% more**, with a 95% whole-problem resampling
interval from a 0.23% saving to a 1.90% increase. It was faster
on four of the ten problems. These runs show no reliable speedup.

| Mean native time on the direct CPUs | Cases | Installed CPU / native | Experimental CPU / native |
| --- | ---: | ---: | ---: |
| Up to 4 ms | 158 | 33.98 | 34.32 |
| Over 4 through 16 ms | 87 | 10.43 | 10.63 |
| Over 16 ms | 75 | 4.36 | 4.36 |
| All | 320 | 8.07 | 8.14 |

Ratios above divide mean costs within each group. The medians of
the 320 individual ratios are 17.30 and 17.63. Fixed costs weigh
heavily on short inputs. See the [launch controls](LAUNCH_COST.md)
and [entry probes](ENTRY_COST.md).

## Replay

Run from the repository root with `PYTHONPATH=.:tests`.
The two offline views use the same estimates and expose separate
native rounds, pooled decisions and the four repeats.

```sh
python3 -B -m experiments.locality.trial_ready_results
python3 -B -m experiments.locality.trial_native_cost --ready
python3 -B -m experiments.locality.operand_view --ready original > ready.html
python3 -B -m experiments.locality.operand_view --ready windows > ready-windows.html
python3 -B -m unittest experiments.locality.test_trial_ready_clients experiments.locality.test_trial_ready_results experiments.locality.test_trial_native_cost
```
