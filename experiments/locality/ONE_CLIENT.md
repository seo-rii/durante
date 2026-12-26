# One experimental client on both worker builds

The [historical comparison](CLIENT_HISTORY.md) and the
[ten-problem check](READY_CLIENTS.md) used different client revisions.
The [final access experiment](TERMINAL_ACCESS.md) measures an
incremental change. None of those comparisons measures one full
experimental client against the installed library on both sets
of inputs.

## Protocol before the common comparison

Fix the installed v15r1 library and the
[dependent access client](https://github.com/seo-rii/durante/commit/a1db5fecfa22f926577367c5b29f10341246edf0)
for **every** executable. Select the revision before examining its
direct results on the new problems. Use the ordinary Release build
and v15r1 runtime, ASLR, equal-length paths, live clock, original
sampling and one frozen worker conversion. No problem, language,
build, input size or time limit selects a different price or client.

Use all [15 registered schedules](trial_uniform_pairs.py) on CPUs
4 and 6. Each input receives ABBA on one CPU and BAAB on the other,
with reversed case order within each schedule. Keep every input,
including the 160 that lack historical worker verdicts.

| Reference | Problems with votes | Direct cases | Executables | Runs per client | Native controls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original worker | 75 | 2,380 | 312 | 9,520 | 6,656 |
| Target-ready worker | 12 | 384 | 48 | 1,536 | 6,144 |

Verify the recorded hashes of both client libraries, engine, model,
all 360 binaries, inputs and expected outputs. Require all 34,912
direct observations to be distinct. The two worker populations
share no program, binary or input. Retain each worker's own
installed estimates and native decisions. Report the two populations
separately. The target-ready results also separate the previous ten
problems from retail pricing and parcel balances. The latter two
problems share their worker observations with the incremental
comparison. They provide one transfer test.

* For accuracy, use the 2,220 eligible historical cases with
  their original deadlines. On the target-ready worker use all
  384 cases at eight original and four intermediate deadlines.
  Keep 256 ms intermediate controls out of the verdict totals.
  Compare the worker, direct installed and experimental estimates.
  Use all four predictions per input, aligned across the inputs
  of each submission. Only a value above the limit times out.
* Keep the mixed native votes and split predictions visible.
  Check the repeated native groups on the original server.
  On the target-ready server retain both native rounds separately
  and pool by input before deciding each submission. Report
  confirmed fixes and regressions against each baseline. Check
  how many new timeout predictions identify a confirmed late input.
* Report timing error and the best possible common multiplier
  and nondecreasing conversion without fitting new prices.
  Compare the 384 repeated experimental cases across the two
  direct studies to check whether gains repeat with a different
  paired control. Preserve all disagreements.
* Sum direct child CPU cost across the complete schedules. Give
  the median per-problem ratio and a 95% interval from 10,000
  whole-problem resamples. Compare against native costs only
  where the same CPU has the four controls on each side.
  Keep 1,964 historical inputs without such controls out of
  that ratio. Show the short inputs separately.

These are diagnostic recordings. Production uses the installed
client and native judging remains enabled.

## Results

**Keep native judging enabled.** Without selecting different rules
by problem, the experimental client corrected 32 submission limits
on the original worker and 44 on the target-ready worker. It still
missed 64 and 79 timeouts respectively. Metering used more CPU time
in both comparisons. The historical problems were available during
development. The newer grid includes intermediate deadlines chosen
to expose mistakes. Neither error rate estimates how often ordinary
submissions would be misjudged.

Count a submission as late when at least one input has unanimous
held-out timeouts. A pass requires unanimous passes on every input.
The rest are mixed. Count an error in the tables when **all four**
predictions disagree with a settled native verdict. For timing
accuracy, take the worse of the two first estimates, one per CPU,
relative to the original native mean. A factor of two includes both
doubling and halving the time.

### Original 75 problems

The 8,880 installed reports and 106,560 native launches cover
2,400 submission limits. Of these, 2,312 settled and 88 remained
mixed. On the 17,760 input limits, 17,247 settled and 513 were
mixed. No submission prediction split.

| Measure | Installed worker | Direct installed | Experimental |
| --- | ---: | ---: | ---: |
| Missed submission timeouts | 96 | 96 | 64 |
| False submission timeouts | 10 | 10 | 10 |
| Missed input timeouts | 254 | 254 | 161 |
| False input timeouts | 133 | 132 | 143 |
| Split input predictions | 2 | 2 | 3 |
| Inputs within a factor of 1.30 | 1,617 | 1,623 | 1,677 |
| Median time error factor | 1.154 | 1.153 | 1.146 |
| 95th percentile | 1.921 | 1.921 | 1.722 |

All 32 corrections recovered timeouts against either baseline
and no submission regressed. They were the same corrections as
in the [scaled index comparison](CLIENT_HISTORY.md#installed-library-and-the-scaled-index-client).
Only 30 identified a confirmed late input. On both GCC builds
of `recency` at 16 ms the hot input timed out, but the clock
predicted a timeout only on the uniform input. Its native votes
were mixed.

Four problems have [repeat recordings](CLIENT_HISTORY.md).
After pooling both rounds by input, the installed and experimental
clients missed six and one submission timeouts respectively on
`ballots`, and five and zero on `recency`. Both unmatched
predictions persisted. No submission errors remained on
`rectsum` or `subsetweights` for either client.

At the input level the experimental client corrected 94 unanimous
errors and introduced twelve against the installed worker. Against
the direct baseline it corrected 92 and introduced eleven.
Changes involving split predictions are separate. The largest
time error was still a factor of 6.828 on
`drift/gcc-diagonal/1048576/random`.

### Twelve problems on the target-ready worker

The two installed launch paths and the common experimental client
all used the same 61,440 worker responses. There were 401 settled
timeouts, 134 passes and 41 mixed submission decisions. Each of
the 44 corrections identified at least one input with eight late
native votes and four late predictions. All 44 corrected the
same submission decisions against either installed baseline. No
submission regressed. None of the three clocks split a submission
prediction on a settled limit.

| Submission limits | Settled | Mixed | Worker errors | Direct installed | Experimental |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original eight | 348 | 36 | 33 | 33 | 21 |
| Intermediate four | 187 | 5 | 90 | 90 | 58 |
| Both grids | 535 | 41 | 123 | 123 | 79 |
| Earlier ten problems only | 447 | 33 | 102 | 102 | 62 |
| Two new problems only | 88 | 8 | 21 | 21 | 17 |

Each error in this table was a missed timeout. The two new problems
share the same native votes as the [incremental experiment](TERMINAL_ACCESS.md#results).
On price lookup, `pricebook/gcc-direct` corrected four limits on
one build (20, 24, 28 and 32 ms). The nine remaining misses there
and all eight on parcel balances survived the change.

At input level, the experimental clock missed 173 timeouts and
added eight on 4,299 settled limits. It corrected 67 worker
decisions. Two late inputs that the worker caught now appeared
to finish on time, both at 2 ms.

| Input | Worker estimate, ms | Direct installed and experimental, ms |
| --- | ---: | ---: |
| `solidtiles/gcc-rolling/128/runs` | 2.002354 to 2.004587 | 1.990500 |
| `unlinking/gcc-records/4096/local` | 2.002705 | 1.999157 |

These two misses already occur with the installed library when
run directly. Relative to that baseline, 66 input decisions changed
from unanimously wrong to unanimously correct and none went the
other way. The worker had one split prediction on individual
input limits, the direct baseline had two and the experiment had
none. Keep splits separate when reconciling the totals.

The experimental estimate was within a factor of 1.30 on 248 of
384 inputs, compared with 218 for either installed path. Its 95th
percentile error factor fell to 2.500 from 3.123 for the worker.
On `twostep/rust-direct/2097152/global`, the four predictions
ranged from 17.532 to 17.542 ms while the original native mean was
94.928 ms. The build still missed 20, 24, 28 and 32 ms.

### Repeating the experimental client

Compare the four estimates in launch order with the
[previous direct comparison](TERMINAL_ACCESS.md). Both used CPUs
4 and 6. The experimental library occupied the same positions.
The other library changed from the stack reload client to the
installed one.

* 853 of 1,536 estimates changed, affecting 254 inputs. The
  four-run ranges overlapped on 244 of these inputs. Two shifted
  entirely higher and eight entirely lower.
* Three individual predictions crossed a deadline among 18,432
  input predictions. All three were at 4 ms. The late count on
  `pricebook/rust-prepriced/131072/global` fell from one to zero.
  This was a confirmed native timeout. On
  `rerouting/rust-inverse/65536/local` the count fell from three
  to one. Native votes were mixed there.
* **All 2,304 submission predictions agreed**, including every
  limit without a settled native result. A longer input in each
  of those builds still predicted a timeout.

## Can the same multiplier work on both?

Even with access to every settled answer, one multiplier cannot
reach both separate minima. Each cell below gives **submission
errors on the original 75 and the newer twelve**, in that order.
For each minimum, break ties by the fewest errors on the other
worker. Keep the scale fixed across every problem and deadline.

| Clock | Current | Minimize original first | Minimize newer first | Separate nondecreasing minima |
| --- | ---: | ---: | ---: | ---: |
| Installed worker | 106 / 123 | 84 / 79 | 277 / 20 | 66 / 8 |
| Direct installed | 106 / 123 | 87 / 79 | 277 / 20 | 66 / 8 |
| Experimental | 74 / 79 | 60 / 50 | 177 / 19 | 45 / 8 |

The [shared comparison](uniform_view.py) checks every exact ratio
of a limit to a relevant prediction. Equal ratios move together
and equality with the deadline still passes. The interactive
control shows whole percentages. The minima use every interval,
including those between whole percentages.

The last column permits a different nondecreasing conversion on
each worker and gives an optimistic bound for any shared one.
Even the experimental clock ranks the passing
`solidtiles/rust-rolling` above the late `batchjoin/rust-direct`
at 32 ms. Their peaks are at least 19.732121 ms and at most
16.902947 ms respectively. The [counter comparison](REPORT_LIMITS.md#one-fixed-client)
asks a separate question about using every counter, including
cases where the [native votes reverse](REPORT_LIMITS.md#when-a-longer-deadline-fails)
across deadlines.

## One order-preserving conversion

Allow a common nondecreasing function of the scalar time, including
a different rate at every distinct peak. For example, at 64 ms
`tails/gcc-fenwick` passed on the original worker with an
experimental peak of 64.116297 ms on every run. On the newer
worker `parcelnet/rust-direct` timed out at that same limit with
peaks from 27.409831 to 27.420282 ms. Any such function that keeps
the former on time must miss the latter.

| Clock | Minimize original first | Minimize newer first | Missed timeouts if every pass must be preserved |
| --- | ---: | ---: | ---: |
| Installed worker | 66 / 32 | 140 / 8 | 139 / 87 |
| Direct installed | 66 / 32 | 140 / 8 | 140 / 87 |
| Experimental | 45 / 17 | 85 / 8 | 106 / 54 |

The first two columns of numbers retain the four-wrong rule.
For a pass we use the lowest peak and for a timeout the highest.
Group equal peaks together, in increasing order. Each converted
time can be rounded up to the first deadline it passes, with one
extra choice for missing every deadline. For each group and
choice, add its two error counts to the best pair for the previous
group at or below that choice. Compare pairs in priority order.
One conversion cannot reach both 45 and eight. If even a single
wrong prediction counts as an error, the second experimental pair
becomes 86 / 8.

The final column asks a stricter question for single runs. **All
four** predictions must pass on every settled native pass. Count
each settled timeout missed on **at least one** run. For a given
peak, the smallest passing deadline at that peak or above is an
upper bound on the converted time. Taking all these upper bounds
together preserves order and leaves the fewest possible misses in
both groups. Where no pass constrains a peak, choose a time above
every deadline.

Of the 896 original and 401 newer timeouts, the experimental
clock must miss at least 106 and 53 respectively on all four runs
under that constraint. One more newer timeout must be missed at
least once. At 28 ms, `shortspan/rust-prefix` passed with a
maximum peak of 23.554423 ms. One peak of the late
`unlinking/gcc-columns` was only 23.549986 ms. Its other three
were 23.622996 ms. These bounds use the recorded decisions and
give no guarantee on fresh inputs.

## Metering cost

Measure direct child CPU time on both CPUs. The historical totals
include 160 inputs without native verdicts. The paired intervals
resample whole problems 10,000 times. The two populations use
different inputs and never share a control.

| Direct comparison | Historical schedules | Target-ready schedules |
| --- | ---: | ---: |
| Cases | 2,380 | 384 |
| Direct installed, seconds | 1,153.281 | 154.435 |
| Experimental, seconds | 1,165.552 | 155.550 |
| Total change | +1.06% | +0.72% |
| 95% resampling interval | +0.33% to +1.80% | −0.30% to +1.71% |
| Median problem change | +1.78% | +0.77% |
| Faster problems | 26 of 78 | 4 of 12 |

For comparison with native execution, use only cases with four
native controls before and four after the metered block on each
CPU. This leaves 416 inputs on 14 historical problems and all
384 newer inputs. Divide the mean of four metered runs by the
mean of sixteen controls across each group.

| Mean native time | Historical cases | Installed → experimental | Newer cases | Installed → experimental |
| --- | ---: | ---: | ---: | ---: |
| Up to 4 ms | 107 | 33.81× → 33.56× | 185 | 33.31× → 32.94× |
| Over 4 through 16 ms | 216 | 11.04× → 11.28× | 109 | 10.09× → 10.28× |
| Over 16 ms | 93 | 3.81× → 3.86× | 90 | 4.24× → 4.31× |
| All matched cases | 416 | 7.21× → 7.31× | 384 | 7.82× → 7.87× |

Each experimental launch used an average of 87.90 ms and
88.41 ms above native execution respectively. This excludes the
worker request path. The largest ratios occur on short inputs.
See the [launch controls](LAUNCH_COST.md) and
[translation trials](ENTRY_COST.md) for the cost of starting
the engine and collecting counters.

## Replay the common comparison

Run from the root of the study checkout on the locality branch.
These commands read the checked archives. The first two JSON files
use the original worker and the third uses the target-ready worker.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_uniform_results --history > earlier.json
python3 -B -m experiments.locality.trial_uniform_results --history-cost > earlier-cost.json
python3 -B -m experiments.locality.trial_uniform_results > recent.json
python3 -B -m experiments.locality.trial_counter_limits > counters.json
python3 -B -m experiments.locality.uniform_view > common.html
for grid in history original windows price-flow price-flow-windows
do
  python3 -B -m experiments.locality.operand_view --uniform "$grid" > "common-$grid.html"
done
python3 -B -m unittest experiments.locality.test_trial_uniform_pairs \
  experiments.locality.test_trial_uniform_results experiments.locality.test_trial_counter_limits \
  experiments.locality.test_uniform_view experiments.locality.test_operand_view
```

Open `common.html` locally. Switch clocks or move the slider to apply
one percentage to both populations. The two charts count errors
when all four predictions are wrong. The section on preserving
passes also counts a timeout missed on a single run. Inspect
individual rows in the five detail pages. The two price and parcel pages show
a subset of the original and intermediate grids. Exporting the
filtered rows keeps their individual predictions and native votes.
