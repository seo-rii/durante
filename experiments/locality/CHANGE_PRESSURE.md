# Does the frequency of branch changes help with longer runs?

## Decision fixed before timing the new problems

[One offline correction](change_pressure.py) takes the same ordinary
counters as the [public worker conversion](PROJECTION.md). It leaves
the installation and the native judge unchanged. The prediction
uses no problem or solver identity, language, input, deadline, measured
CPU time or earlier reports. There is no training step at inference.

Let B count sampled blocks, H branch pairs, C changes after subtracting
periodic changes, A address observations and R region insertions.
Let p be the existing price of a change in nanoseconds. Add the
integer floor of the following charge to the public estimate in ns.

```text
2 C p × min(1, 3 C / H)^4 × (R / (R + 64))^2 × A / B
```

The extra charge is zero when C or R is zero, including both cases
of a zero denominator. Use exact products until the final division.
The cap bounds the extra to twice the original change charge. The
fourth power concentrates it on frequent changes. The other terms
dampen the effect when few regions or addresses were observed.
This is a hypothesis about overlapping costs. The counters cannot
establish that a branch change and a memory access occurred together.

We tried multiple feature combinations and weights on 1,660 cases
from 55 historical problems. These cases informed model design.
Compare public and adjusted times for both installed v15r1 reports
and the final direct client. Recheck earlier transfer cases and
the XOR and decision tree studies separately. We already
knew their earlier results.

Use three new problems with two methods in both C++ and Rust on
six inputs each. Run the installed v15r1 worker, first with the
same limit grid from 2 to 256 ms and then with the ordinary
measurements on CPUs 0 and 2. The input registrations and request
hashes must precede the first capture. Preserve both predictions
on each CPU. Compare the first one on each CPU and count four-run
changes separately.

Report individual deadline decisions and whole submissions. Reserve
the first of three native votes on each CPU as a baseline. Use the
four later votes at each limit and the mean of the four later CPU
times at the largest limit. Check factor errors, same-language
method ratios and clear method orders. A clear pair needs a native
gap of at least 1.25× in the same direction on both CPUs. Report
mixed votes separately. Keep any selected stress limits outside
the independent test. Gains only on the development set are
insufficient to change the public worker clock.

## Results on the three new problems

**One missed timeout accounts for the entire improvement.** At 32 ms
the adjusted estimate correctly rejects one linehaul input and hence
its submission. Across the new problems the number of consistently
wrong submissions fell from 7 to 6 out of 93. The worst timing error
remained 2.48×. We keep the public worker clock and prices unchanged.
The adjustment is diagnostic only. The native judge retains authority.

The [fixed rule](https://github.com/seo-rii/durante/commit/49650314a94a0589b7cc8bb78a9e9bd2642e4416)
and [worker requests](https://github.com/seo-rii/durante/commit/b65ac60805f64bb32f5de82bfbc6083aa389f72a)
preceded the first native run. We [registered the direct clients](https://github.com/seo-rii/durante/commit/1da142eb4d6872a7976f5ea52b63b75d06ff5f8e)
before starting their comparison. The [registration check](trial_change_panel.py)
found no overlap in case names, executable hashes or input hashes
with the 2,194 previously registered cases. Each problem contributes
two methods in C++20 and Rust 2024, each run on the same six inputs.
That gives 12 executables, 18 distinct inputs and 72 cases.

* [Linehaul](linehaul.py) matches two groups of N positions on a
  line to minimize total distance. The [C++](linehaul.cpp) and
  [Rust](linehaul.rs) programs sort both groups or scan a histogram.
  For N of 4,096, 32,768 and 262,144, the coordinate range has
  either 256 or 2,097,152 possible values.
* [Room keys](roomkeys.py) makes N requests with space for N/16 keys
  and evicts the least recently used key. The [C++](roomkeys.cpp)
  and [Rust](roomkeys.rs) programs maintain a linked list or skip
  stale requests in a queue. For N of 4,096, 65,536 and 524,288,
  global requests draw from all N rooms. Local requests usually draw
  from 64 rooms and use the full range when the low three bits are zero.
  The output counts issues and sums the request number times the
  room number for each issue.
* [Rotation order](suffixorder.py) sorts all cyclic rotations of a
  four-letter string, breaking ties by starting position. It sums
  rank times starting position, both one-based. The [C++](suffixorder.cpp)
  and [Rust](suffixorder.rs) programs double the prefix length using
  comparison sorting or counting sorting. Strings of length 1,024,
  8,192 and 65,536 use a fresh draw per character or repeat a
  32-character word.

### Deadline decisions

The grid doubles from 2 through 256 ms of CPU time. Each input at
each limit has three native runs on CPU 0 and three on CPU 2, or
3,456 launches in this panel. The last two on each CPU must agree
for an input to have a reference verdict. One unanimous timeout
decides a submission even if another input splits. Acceptance requires
unanimous passes on all six inputs. We exclude the remaining splits.
Each predicted submission uses the maximum of six estimates from the
same pass. Only values strictly above the limit time out.

A stable error means all four predictions disagree with the reference.
Arrows go from the public conversion to the adjustment on the same
reports. Both the installed worker and the final direct client gave
these counts.

| Problem | Settled input limits | Split | Stable errors | Settled submission limits | Split | Stable errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| linehaul | 186 | 6 | 3 → 2 | 31 | 1 | 2 → 1 |
| roomkeys | 185 | 7 | 8 → 8 | 30 | 2 | 3 → 3 |
| suffixorder | 189 | 3 | 4 → 4 | 32 | 0 | 2 → 2 |
| All three | 560 | 16 | 15 → 14 | 93 | 3 | 7 → 6 |

On the first run on each CPU the native baseline got 554 and 557
input decisions right, and 91 and 93 submissions. On both CPUs
the installed worker went from 545 to 546 correct input decisions
and from 86 to 87 correct submissions. The direct client gave the
same first-run counts. All four predictions agreed within each
conversion on each settled decision. Missed input timeouts fell
from 13 to 12 and false timeouts stayed at two. All submission
errors were missed timeouts. No settled decision regressed.

For `linehaul/gcc-sorted/262144/wide` all six native runs timed out
at 32 ms. The four later native runs at 256 ms averaged 40.959 ms.
The installed estimate rose from 28.249 to 37.133 ms in every pass.
The direct estimate rose from 28.242 to 37.131 ms. Both crossed
the same limit for the same reason, so this is one correction.

### CPU time and method comparisons

For each case we take the larger of the two first-run error factors
against the mean of the four later native CPU times at 256 ms.
The factor is the larger of estimate divided by reference and its
reciprocal. The [method comparison](trial_change_ratios.py) applies
the same rule to the ratio of two methods for one compiler and input.

| Reports | Conversion | Median factor | p95 | Worst | Within 1.30× of 72 | Method ratio p95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Installed v15r1 | Public | 1.135 | 2.017 | 2.481 | 56 | 1.748 |
| Installed v15r1 | Adjusted | 1.130 | 2.017 | 2.481 | 58 | 1.647 |
| Direct signed loop | Public | 1.135 | 2.045 | 2.482 | 57 | 1.747 |
| Direct signed loop | Adjusted | 1.133 | 2.045 | 2.482 | 59 | 1.651 |

All four rows put 25 of 36 method ratios within 1.30× and ordered
all 18 clear pairs correctly on both CPUs. Only one roomkeys pair
had a clear native gap. The two additional cases within 1.30×
in each client both came from linehaul.

The largest remaining installed error was
`roomkeys/gcc-list/524288/global`. Its native mean was 15.6305 ms.
The charge added just 215 to 217 ns, leaving all four estimates
between 6.299 and 6.309 ms. At 8 ms every native run timed out
and every estimate passed. At 16 ms the later native votes split.
The new charge leaves the 2.48× underestimate almost unchanged.

### Measurement cost

These totals cover 288 completed runs per row on the new cases.
The native row uses the four later runs per case at 256 ms.
The installed worker used CPUs 0 and 2. The two [direct clients](ROW_DEPENDENCIES.md)
used CPUs 1 and 2. The original direct client serves as a control.

| Run | CPU seconds | Relative to native |
| --- | ---: | ---: |
| Native | 3.421157 | 1.000× |
| Installed v15r1 | 26.976185 | 7.885× |
| Original direct | 28.925495 | 8.455× |
| Direct signed loop | 27.451083 | 8.024× |

These are CPU costs of collecting the observations. Both conversions
reuse the same reports. The experiment measures neither submission
latency nor the incremental cost of applying the formula in a worker.

## Previously known problems

The first row informed the rule. Earlier results were already known
for all other rows below. Each cell with an arrow counts stable errors
on that panel's settled decisions. None contributes to the three new
problems above.

| Panel | Cases | Settled input limits | Installed errors | Direct errors | Settled submission limits | Installed errors | Direct errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 55 historical problems | 1,660 | 12,894 | 200 → 190 | 196 → 186 | 1,698 | 45 → 41 | 43 → 39 |
| [Unseen](UNSEEN.md) | 72 | 562 | 12 → 10 | 13 → 11 | 95 | 6 → 4 | 6 → 4 |
| [Prospective](PROSPECTIVE.md) | 72 | 558 | 9 → 9 | 9 → 9 | 93 | 6 → 6 | 6 → 6 |
| [Branches](BRANCHES.md) | 24 | 185 | 7 → 7 | 4 → 4 | 29 | 5 → 5 | 2 → 2 |
| [XOR](XORNEAREST.md) | 24 | 184 | 4 → 4 | 5 → 5 | 30 | 1 → 1 | 1 → 1 |

## Replay and limits

From the repository root, run the focused tests and score the pinned
reports. The [scorer](trial_change_score.py) reproduces each public
estimate in acquisition order before applying the adjustment. It
checks alignment of executable, input and expected output bytes.
The original outputs and reports stay unchanged.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_change_pressure \
  experiments.locality.test_trial_change_panel \
  experiments.locality.test_trial_change_ratios \
  experiments.locality.test_trial_change_score
python3 -B -m experiments.locality.trial_change_score > change-summary.json
```

Read `cohorts.changes.adjustments` for the independent comparison,
`cohorts.changes.cost` for CPU totals and `new_problems` for the
breakdown. The top-level launch count includes earlier panels.
Selected stress limits are outside this test. Multiple limits reuse
the same inputs and both clients share the native references. With
only one corrected build at one limit and little change in the large
roomkeys error, the evidence for a general improvement is limited.
