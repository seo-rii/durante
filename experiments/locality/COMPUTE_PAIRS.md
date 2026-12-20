# Can a paired update share a sample with a compute cost?

## Plan before timing ballots and rectangle sums

[Integer memory operands](INTEGER_OPERANDS.md) still missed all eight
submission timeouts on drift and coverage. In the drift binaries, two
loads and two stores met the address checks. The encoded read count
also carried a shift cost. Comparing that entire word with the number
of instructions rejected the sample.

Use the low byte when the only other fields are a compute tag and a
nonzero cost. Continue charging the original cost. Keep the same
branch callback, address checks, distance bands, clocks and prices for
every input. Both direct clients use the v15r1 runtime. Neither client
replaces the installed worker.

| Direct client | SHA-256 |
| --- | --- |
| Integer memory operands | `6506c9eeec0dc9aa626a9ec7206004023bc8313b9b905852335837b80f1024df` |
| With compute metadata | `4babfdc040d0fcf642ac0cef2829540c68ac1bb9796f136d77e5109da2a350d3` |

The development set includes keyslots, rainfall, credits, drift and
coverage. We also inspected the three change problems in the pilot.
Report all [earlier results](JUDGE_GRID.md) separately from the
[transfer inputs](trial_compute_pairs.py). Preserve the original
71-problem comparison and the selection for its repeat.

* [Ballots](ballots.py) accumulates the absolute lead in the district
  that just reported. Keep both candidates' totals or only their
  difference. The vote sequence stays fixed as the district order
  changes from sequential to scattered.
* [Rectangle sums](rectsum.py) queries a fixed grid using a summed-area
  table or a prefix per row. Restrict the queries to the middle or
  allow them anywhere. This is a control for read-heavy code.

Keep all 64 inputs across both problems, including any builds without
qualifying pairs. Verify that all eight binaries and sixteen inputs
differ from the earlier 2,434 cases. Do not change the clients, prices
or cutoffs after seeing the results.

Use the [original voting rules](PAIRED_UPDATES.md#tests-of-transfer).
The worker runs on CPUs 0 and 2 with eight limits from 2 to 256 ms.
The direct clients run on CPUs 1 and 3 in both orders. Report median
and p95 timing factors, counts within 1.30×, corrections and new
errors for both individual limits and complete submissions, and total
metering CPU time. Keep split native votes separate. Only native
worker runs at the actual limits determine the reference verdicts.

Replay all 2,252 earlier direct cases with worker references for 2,092.
Report the [selected limits](WINDOWS.md) separately. Check all four
direct estimates against the [second native recording](JUDGE_GRID.md)
on the six problems with the largest installed errors.

## Results

**Keep native judging enabled.** The compute change
improved the decisions that led us to try it. It missed the same
timeouts as both other clients on the new problems. This study uses
the [experimental implementation](https://github.com/seo-rii/durante/commit/ad044f49ff3ad040f7879244c668cc1257691072).
The installed worker and clock remain unchanged.

The original recording contains 103,488 native worker launches and
8,624 installed reports for 2,156 inputs across 73 problems. For a
submission to pass, every input must pass unanimously. For a timeout,
at least one particular input must time out unanimously. Exclude the
rest from accuracy counts. A stable prediction error below means that
all four estimates disagree with the settled native verdict.

### Earlier 71 problems

There were 2,186 settled submission limits and 86 split decisions.
Each client's first prediction on either CPU gave the same submission
error counts as all four predictions together.

| Estimate | Missed timeouts | False timeouts | Inputs within 1.30× of native time | Median factor | p95 factor |
| --- | ---: | ---: | ---: | ---: | ---: |
| Installed | 85 | 9 | 1,537 / 2,092 | 1.153 | 1.888 |
| Integer operands | 67 | 9 | 1,575 / 2,092 | 1.147 | 1.751 |
| With compute metadata | 63 | 9 | 1,581 / 2,092 | 1.147 | 1.740 |

The compute change fixed GCC Cartesian drift at 8 and 16 ms, Rust
diagonal drift at 16 ms and GCC split rainfall at 16 ms. No settled
submission regressed. Both experimental clients got the order right
on 519 of 526 clear method comparisons, versus 518 for the installed
one.

Individual inputs exposed a tradeoff. Of 16,736 input limits, 489
had split votes. Stable errors went from 343 installed to 290 with
integer operands and 283 with compute metadata. The latter change
fixed ten errors and introduced three false timeouts.

* GCC Cartesian drift, 131,072 local, 8 ms
* GCC split rainfall, 262,144 cyclic, 8 ms
* GCC split rainfall, 262,144 random, 16 ms

On the [eleven large misses](JUDGE_GRID.md), nine timed out on the
same input across both native recordings. Integer operands still
missed five. Compute metadata missed four, on Rust breadth-first
branch layout, Rust weighted credits, GCC diagonal drift and Rust
trie prefixes. At the separately [selected limits](WINDOWS.md),
both experimental clients missed 67 of the 83 settled targets, down
from 69 installed. These targets deliberately concentrate errors.

### Two new problems

The [registration](trial_compute_pairs.py) found no shared binary or
input with the 2,434 previous cases. All three clients made the same
verdict errors on all four predictions. The two experimental clients
placed 42 of 64 timings within 1.30×, versus 43 installed. All three
ordered 17 of 21 clear method pairs correctly.

| Native votes per input | Settled submissions | Missed timeouts | False timeouts | Wrong input limits / settled |
| --- | ---: | ---: | ---: | ---: |
| Original four | 62 / 64 | 6 | 1 | 22 / 504 |
| Second four | 60 / 64 | 7 | 0 | 23 / 501 |
| All eight | 59 / 64 | 6 | 0 | 20 / 494 |

The worst timing factor on the first run was 6.36× with compute
metadata, on the largest scattered Rust district totals. The second
recording repeated **all** 3,072 native launches with the same inputs
and limits. Predictions stayed fixed. All six pooled misses were
on ballots. The predicted timeout for the GCC summed-area table at
8 ms was a false timeout in the first recording and split across
both. The median ratio of second to first control times was 0.981.
The largest change in either direction was a factor of 1.81.

### Metering cost

The two direct clients ran in both orders on 2,316 inputs. This
includes 160 without eligible worker references. Across 18,528
metered runs and 5,632 native controls, metered CPU time went from
936.566 to 937.249 seconds (+0.073%). There is no demonstrated
speedup. On the earlier matched inputs it went from 862.339 to
864.483 seconds, and on the two new problems from 19.976 to 19.789.

## Replay

From the repository root, run the following commands. Open the HTML
locally to inspect all original votes, filter the earlier and new
problems separately, select the first measurement on either CPU or
all four predictions, and export the matching rows. The repeat JSON
keeps the second and pooled votes separate from the original viewer.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_compute_pairs \
    experiments.locality.test_trial_compute_score experiments.locality.test_trial_compute_repeat \
    experiments.locality.test_operand_view experiments.locality.test_trial_counters
python3 -B -m experiments.locality.trial_compute_score > compute.json
python3 -B -m experiments.locality.trial_compute_repeat > repeat.json
python3 -B -m experiments.locality.operand_view --compute > compute.html
python3 -B -m experiments.locality.trial_counters row-compute > compute-counters.jsonl
```

For a fresh direct capture of the two new problems, set the paths to
the v15r1 runner and the two pinned clients. Repeat on CPU 3 with a
separate output path. To capture the other groups, use the keys in
`trial_compute_pairs.PANELS` as the cohort names.

```sh
python3 -B -m experiments.locality.trial_compute_pairs --cohort compute --cpu 1 \
    --drrun "$DRRUN" --base "$INTEGER" --plus "$COMPUTE" --capture compute-cpu1.json.gz
```
