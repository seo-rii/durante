# What does the full experimental client cost?

The [scaled index comparison](INDEXED_STREAM.md) found a repeated
improvement on a new program. That test measured the cost of one
additional change. To measure the accumulated effect of all changes,
run the **installed v15r1 library** and the **full experimental
library** as direct clients under the same engine. Keep the installed
worker's historical reports separate. The worker and the direct
baseline use identical library bytes but have different launch paths.

## Follow-up plan before the direct baseline runs

Use the [nine original schedules](trial_indexed_baseline.py) in full,
including programs for which the worker has no matching native grid.
Use v15r1, the original sampling settings, the frozen model and its
worker conversion for both libraries. Keep paths equal in length,
leave ASLR enabled and pin the runs to CPUs 0 and 2. Each case runs
ABBA or BAAB with the opposite order and reversed case order on the
other CPU. Keep the original number of native controls on each side.
Check 2,380 cases across 78 problems. The 25,696 launches include
9,520 for each library and 6,656 native controls.

Report total metering CPU time, the median per-problem ratio and
a 95% interval from 10,000 resamples of whole problems. Use the
same 2,220 eligible cases and original server on 75 problems for
accuracy. Keep the 160 direct-only cases in the cost comparison.
Check both missed and false timeouts and retain mixed native decisions
separately. Do not pool timings across client pairs or use the
target-ready server's later workloads to fill gaps in these schedules.

All of these earlier problems have been seen before. This is a
retrospective regression and cost check. It cannot establish how
well the experimental library generalizes to an unseen program.

## What the historical comparison measures

All three comparisons below use the same 8,880 installed reports and
106,560 native launches from the original worker. Keep one original
result per limit even for the four problems with repeat recordings.
Use the repeats to check the same predictions separately. Direct
client timings include both CPUs and all repetitions. A paired
interval resamples all 78 problems 10,000 times and preserves the
two clients within each problem.

Of 2,400 submission limits, 2,312 had a settled native result. Of
17,760 input limits, 17,247 settled. All clocks use the same
conversion. Count an error in these tables only when all four
estimates were wrong. Report mixed predictions separately.

### Two reads followed by a zero test

[Compare](trial_tested_pairs.py) the saved-register client with
the [two-read rule](TESTED_READS.md) on CPUs 1 and 3. All 32
submission corrections relative to the worker were missed timeouts.
There were no submission regressions.

| Measure | Installed worker | Saved register | Two reads |
| --- | ---: | ---: | ---: |
| Missed submission timeouts | 96 | 69 | 64 |
| False submission timeouts | 10 | 10 | 10 |
| Best common multiplier, errors | 84 | 64 | 60 |
| Best nondecreasing conversion, errors | 66 | 49 | 45 |
| Missed input timeouts | 254 | 174 | 162 |
| False input timeouts | 133 | 143 | 143 |
| Inputs within a factor of 1.30 | 1,617 | 1,670 | 1,678 |

No submission predictions split. Each clock split on two input
limits. Relative to the worker, the two-read client corrected 94
input decisions and regressed on 12. Relative to its immediate
predecessor it corrected twelve input decisions with no regressions.

The five new submission corrections were on `recency` at 8 and
16 ms. They recurred with the second native recording. **Only
three identified a confirmed late input.** At 16 ms both GCC
builds predicted a timeout on a different input whose votes were
mixed. Running the two native rounds together still left those
two unmatched predictions.

The time error for one input is the larger factor between its original
native mean and the first estimate on each CPU. The 95th percentile
was 1.921 for the worker, 1.751 for saved registers and 1.722 for
two reads. The best common conversions above have access to the
answers. They bound what a change to the scalar time alone could do.

Child CPU time rose from 1,265.362 to 1,267.619 seconds (+0.18%).
The median problem changed by +0.28% and 37 of 78 ran faster.
The 95% interval was −0.92% to +1.28%. This comparison does not
show a repeatable saving.

### Indirect lookup before a store

[Adding the lookup](GATHER_STORE.md#results) did not move any of the
four submission predictions across any of the 2,400 historical
limits, including those with mixed native votes. Both direct
clients on CPUs 1 and 3 still missed 64 submission timeouts and
added ten. The best common multiplier left 60 errors and the best
nondecreasing conversion left 45. Each client placed 1,679 inputs
within a factor of 1.30. The 95th percentile was 1.722 for both.

Only two input decisions changed on any pass. Both timed out
natively at 4 ms.

| Input | Predictions over 4 ms before | After |
| --- | ---: | ---: |
| `cargoes/rust-sweep/16384/ordered/short` | 3 of 4 | 2 of 4 |
| `xornearest/rust-trie/9/local` | 1 of 4 | 0 of 4 |

The second change made a split prediction a unanimous miss. Missed
input timeouts rose from 162 to 163, with 143 false timeouts in
both arms. Neither change reversed a unanimous decision. The two
unmatched `recency` predictions above persisted on both clients.

Total child CPU time went from 1,141.605 to 1,146.444 seconds
(+0.42%). The median problem changed by +0.55% and 35 of 78
ran faster. The 95% interval of −0.27% to +1.10% includes zero.
The base here used the same library as the second arm in the
previous comparison. These are fresh measurements. Compare times
within each pair.

As a repeatability check, compare the **same** two-read library
on both occasions. Both used CPUs 1 and 3, with a different
paired client and reversed positions within the block. Although
8,414 of 8,880 estimates changed in nanoseconds, only six of 71,040
individual predictions moved across their limit. They involved the
two inputs above and `sensors/gcc-batched/3145728/32/32` at 8 ms.
None switched between two unanimous outcomes. All 9,600 submission
predictions agreed. These repeats give no reason to attribute the
change on either 4 ms input to the new rule.

### Installed library and the scaled index client

On CPUs 0 and 2, measure the installed library directly against
the full [scaled index client](INDEXED_STREAM.md). The two installed
launch paths gave the same 9,600 submission predictions across all
limits. At input level, 32 predictions differed on ten limits,
four of which had mixed native votes. Three settled input limits
switched from one unanimous prediction to the opposite. At 16 ms
the direct client added a false timeout on
`echo/gcc-direct/65536/128/before`. At 2 ms it avoided false
timeouts on `readcalls/gcc-buffer/32768` and
`windowmax/gcc-deque/4096/rising`. No change to the library was
needed for these differences.

| Measure | Installed worker | Installed direct | Scaled index direct |
| --- | ---: | ---: | ---: |
| Missed submission timeouts | 96 | 96 | 64 |
| False submission timeouts | 10 | 10 | 10 |
| Best common multiplier, errors | 84 | 86 | 60 |
| Best nondecreasing conversion, errors | 66 | 66 | 45 |
| Missed input timeouts | 254 | 254 | 161 |
| False input timeouts | 133 | 132 | 143 |
| Split input predictions | 2 | 2 | 3 |
| Inputs within a factor of 1.30 | 1,617 | 1,622 | 1,681 |
| 95th percentile time error | 1.921 | 1.920 | 1.722 |

Relative to either installed baseline, the experimental client
corrected 32 submission decisions with no regressions. These were
the same 32 corrections as in both earlier comparisons. All were
timeouts. Of 896 confirmed late submissions the experimental client
missed 64, found a confirmed late input on 830 and timed out only
on a mixed input on two. Those were the same two GCC builds on
`recency` at 16 ms.

At input level, 92 unanimous misses became unanimous hits relative
to the direct baseline. Eleven inputs gained a false timeout. For
example, both GCC builds of `credits` passed at 8 ms on both
32,768-item inputs. The experimental library predicted timeouts
on all four combinations.
Changes involving a split prediction are excluded from those two
counts. Relative to the installed worker the figures were 94
corrections and twelve regressions.

Child CPU time on the 2,380 direct cases increased from 1,147.832
to 1,156.999 seconds (+0.80%, 95% interval +0.03% to +1.65%).
The median problem used 0.21% less and 41 of 78 ran faster. A
majority of problems improving slightly did not save CPU time in
total.

## Cost on matching native controls

For each of 416 inputs on 14 problems, take the mean of sixteen
native controls. Each CPU supplied four controls before and four
after the metered block. Compare with the mean of the four runs
of each direct client. The table divides group means. It excludes
the first 1,964 inputs without paired controls, even when a
historical native time exists for those inputs.

| Direct client pair | All 416, first → second | Up to 4 ms, count | Up to 4 ms, first → second | Above 16 ms, count | Above 16 ms, first → second |
| --- | ---: | ---: | ---: | ---: | ---: |
| Saved register → two reads | 8.98× → 9.07× | 100 | 46.50× → 47.53× | 98 | 4.54× → 4.52× |
| Two reads → lookup | 7.21× → 7.17× | 111 | 33.85× → 33.38× | 97 | 3.82× → 3.86× |
| Installed → scaled index | 7.31× → 7.41× | 104 | 36.10× → 36.15× | 104 | 3.81× → 3.88× |

Native timings changed between comparisons, so the inputs in each
duration group can change. The second set of native controls cost
0.32%, 0.14% and 0.55% more than the first in the three experiments.
In the last pair, the indexed client used an additional 95.18 ms
per launch over native, including 71.64 ms of user time and
23.54 ms of system time. See [launch controls](LAUNCH_COST.md)
for the cost of starting the engine and collecting a report. These
measurements exclude the Aonohako request path.

## Replay

Run at the repository root. Each score includes the original
worker votes, predictions, changes, conversion bounds and paired
CPU costs. The three cost reports use just the matched controls.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_saved_score --tested > two-reads.json
python3 -B -m experiments.locality.trial_saved_score --gather > lookup.json
python3 -B -m experiments.locality.trial_saved_score --indexed-baseline > indexed.json
python3 -B -m experiments.locality.trial_native_cost --tested > two-reads-native.json
python3 -B -m experiments.locality.trial_native_cost --gather > lookup-native.json
python3 -B -m experiments.locality.trial_native_cost > indexed-native.json
python3 -B -m unittest experiments.locality.test_trial_saved_score \
  experiments.locality.test_trial_indexed_baseline experiments.locality.test_trial_native_cost
```

The [common comparison](ONE_CLIENT.md) repeats both the original
and target-ready schedules with one later experimental client.
