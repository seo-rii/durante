# One worker projection across programs

The [local command](TRIAL_RUN.md), [saved-report command](default_model.py)
and Aonohako's `durante-reference simulate` report two times from one
set of counters. The top level retains the Milan estimate and its
development band. Use `worker_projection` for a comparison with the
local worker measurements. It has its own nanoseconds, rounded-up
milliseconds and optional limit comparison. No case name, input size,
language, CPU number, runtime measurement or deadline selects a price.

The [installed v15r1 study](V15R1.md) applies these same coefficients
to a newer sampler. It compares both installed clients on identical
native targets and follows the largest errors from the earlier worker.

**Keep native judging enabled.** In validation with whole groups of
problems held out, each CPU had 94 missed timeouts and 125 false
timeouts on 12,894 settled comparisons. A first native worker run
made 57 and 68 errors on the respective CPUs. The local conversion
does not establish accuracy on a different host, kernel or page policy.

## What changed

The [earlier conversion](STARTUP.md) assigned a common slope and offset.
It preserved all strict orders but could only change method ratios by
shrinking gaps toward one. The [current conversion](worker_clock.py)
keeps a common slope and corrects for work mix. A sample's instruction
cost and original pressure can now change its position relative to
another method. Sampled load delays retain the base rate.

For a validated report let n be the original estimate rounded up in
nanoseconds. Use the unchanged prices in [model.json](model.json).
There are T = 1,000,000,000 ticks per nanosecond and M = 1,000,000.

```text
I = instructions × price[instructions]
P = pressure_x128 × price[pressure_x128] + excess_x4 × price[excess_x4]
H = floor(P × branch_pairs / blocks) if blocks > 0, else 0
A = (1,154,404 × n + 508,804 × M) × T
B = 812,508 × I + 130,631 × P − 454,819 × H
projected_ns = ceil((A + B) / (M × T))
```

P uses the original counters. The linear price of `load_delay_x4`
already enters n and is excluded from P. Retain full integer precision
through the signed sum. Both clocks pass an exact deadline and fail
one nanosecond over. The saved-report command requires the same
validated output evidence before it simulates a verdict on either
clock. A standalone work report has no such evidence.

## Fitting and validation

All coefficients come from 1,660 executable/input combinations on
55 problems measured with [Writeback](WRITEBACK.md). There are 830
same-language method pairs. The [offline fit](trial_projection.py)
uses the first estimate per CPU. For a given build and input, it
averages the two first estimates and uses the mean of the four later
native worker runs at that batch's highest deadline as the target.
The first native trial stays out of the fit. All six native launches
must complete for a duration to be usable. Incomplete method pairs
stay out of the fit. All available deadline votes still count.

Start with the [joint fit](STARTUP.md) on the training portion, giving
a rate m and an offset b. Use milliseconds for the following fit. Let
q be the affine prediction. The four columns in X are the affine launch
cost including b and the costs of I, P − H and H scaled by m, averaged
over the two CPUs. Fit fractional adjustments z to q + Xz. With r the
log of predicted time divided by target time, minimize

```text
sum rho(r) + 0.5 × sum rho(r_left − r_right) + 0.5 × dot(z, z)
rho(x) = 0.25² × (sqrt(1 + (x / 0.25)²) − 1)
```

The second sum uses pairs from the same problem, input and language.
The soft loss limits the effect of large residuals. The penalty pulls
each adjustment toward the original rate. The implementation starts
at zero and performs up to 16 reweighted Gauss–Newton steps, stopping
below a maximum absolute step of 0.0000001. Round the final rates to
parts per million and the offset to integer nanoseconds. At inference
there is one fixed set of coefficients and no numerical fitting library.

We examined multiple features on this history, including finer splits
by branch changes. Some improved absolute fit but lost clear method
orders. The 24 folds measure the chosen fitting procedure after this
exploration. They do not constitute an untouched test of model design.
Each fold excludes every problem and binary in its batch from both
the affine baseline and the four adjustments. The full fit is checked
against the live constants. The two [density problems](PAGE_POLICY.md)
and the three [new problems](UNSEEN.md) supplied no calibration data.

## Historical Writeback results

A factor compares the larger of prediction and target to the smaller.
Report the worse factor across CPUs 0 and 2. Method ratios compare
two times on the same CPU. Count an order as correct only if **both**
first estimates pick the faster method. The 446 clear pairs had the
same faster method on both CPUs with a gap of at least 1.25× on each.

| Reading | Time within 1.30× out of 1,660 | Median | p95 | Ratio within 1.30× out of 830 | Agreed order out of 732 | Clear order out of 446 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First native worker run | 1,434 | 1.121 | 1.454 | 641 | 629 | 437 |
| Original Milan | 558 | 1.426 | 2.282 | 515 | 648 | 438 |
| Affine baseline, held out | 1,021 | 1.229 | 1.908 | 518 | 648 | 438 |
| Worker projection, held out | 1,062 | 1.221 | 1.894 | 585 | 651 | 438 |

The baseline uses the original exact fractions for factors and
ceilings for deadline comparisons. The worker projection uses integer
nanoseconds throughout scoring. All four individual projected readings
were equal for 965 cases, and 1,606 had a maximum spread of 1% or less.
The worst time error was 9.04×. Repeatability alone gives no accuracy
guarantee.

Use only the four later votes at **each** deadline to select settled
outcomes, and reserve the first vote on each CPU for comparison. Of
13,280 case/deadline combinations, 386 had mixed later votes. In 385
paired comparisons exactly one method finished. The last column counts
cases in which both decisions identified that sole finisher.

| Reading | CPU | Missed timeout | False timeout | Correct out of 12,894 | Sole finisher out of 385 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First native | 0 | 23 | 34 | 12,837 | 367 |
| First native | 2 | 35 | 33 | 12,826 | 360 |
| Milan | 0 and 2 | 433 | 26 | 12,435 | 260 |
| Affine | 0 | 122 | 129 | 12,643 | 296 |
| Affine | 2 | 121 | 129 | 12,644 | 297 |
| Worker projection | 0 and 2 | 94 | 125 | 12,675 | 314 |

Applying the final clock to its own calibration cases gives 1,094
times and 589 method ratios within 1.30×, with 206 and 205 deadline
errors. Keep those in-sample counts separate from the table. The
[paired replay](DISPATCH.md) uses the same omitted clocks with later
versions of the client. It also evaluates the actual frozen clock.

### Near a timeout and over a whole submission

Easy limits can hide errors near the transition. For each case take
the highest settled timeout and the lowest settled finish. Both must
be present and in increasing order. There were 1,130 such cases and
530 with only one outcome. The second column counts predictions that
got **both** ends right.

For a submission, require the same executable to finish every
worker-eligible input at one common per-input limit. A settled timeout
on any input decides the submission. A pass requires all inputs to
have settled finishes. All other results remain unresolved. This
gave 1,698 settled executable/limit decisions out of 1,760.

At 391 of 440 problem/limit combinations all four submissions had
settled decisions. In 71 of those some passed and others timed out.
Count a match only if the predicted set of passing builds was exact.
Each CPU uses its own first predictions throughout.

| Reading | Both ends of 1,130 | Submissions of 1,698 | Missed timeout | False timeout | Exact sets of 391 | Split sets of 71 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native on CPU 0 | 1,078 | 1,689 | 3 | 6 | 387 | 68 |
| Native on CPU 2 | 1,067 | 1,682 | 11 | 5 | 378 | 64 |
| Milan on either CPU | 688 | 1,610 | 87 | 1 | 344 | 41 |
| Affine on CPU 0 | 922 | 1,638 | 48 | 12 | 357 | 47 |
| Affine on CPU 2 | 923 | 1,638 | 48 | 12 | 357 | 47 |
| Worker projection on either CPU | 953 | 1,646 | 46 | 6 | 362 | 51 |

The held-out projected peak of every passing program was below the
peak of every failing program **within each** of the 71 split sets.
Even with the correct answers available in hindsight, one multiplier
could separate at most 60 sets. One common nondecreasing mapping
could separate at most 64. These are [upper bounds](trial_submissions.py)
for the recorded predictions. They show why selecting a single new
speed factor cannot repair every deadline. No such mapping is applied.

## Choosing among four programs

On each input, compare the two methods in both compiled languages.
For each CPU, divide the actual worker time of the predicted winner
by the time of the fastest of the four. Keep the worse CPU and, for
a predicted tie, the slowest tied program. Repeat after summing all
inputs of each problem. A problem with an incomplete group of four
is excluded from the sums. All 415 historical inputs were complete.

| Choice using | Fastest on both CPUs out of 415 | Within 10% | Within 25% | Clear wins out of 86 | Fastest problem totals out of 55 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First native run | 215 | 300 | 377 | 77 | 37 |
| Original Milan | 216 | 304 | 369 | 73 | 30 |
| Worker projection, held out | 221 | 310 | 375 | 76 | 31 |

The 86 clear wins require the same fastest build on both CPUs and a
runner-up at least 1.25× as slow on each. Even with the projection,
the worst single choice on Writeback took 3.78× the best time on
`opcodes/3145728/repeating`. The worst whole-problem choice took
1.57× on `junctions`. These measures reflect the cost of choosing a
solver. They can disagree with absolute time accuracy.

## What the installed worker can predict

The original Aonohako installation used client `646c37af` for
[6,640 complete reports](INSTALLED.md) on these same 1,660 cases.
Each program and input has two reports per CPU. Match a report by
its registered request hash and CPU before selecting the first
reading. Keep the original native worker votes, reference times
and the 24 Writeback folds. No installed report contributes to the
fit. This comparison measures transfer to the counters actually
available in the worker. The maximum duration error is the worse
factor over both CPUs.

The 6,640 metered runs used 543.158 CPU seconds in total. The
corresponding two later native readings per case and CPU used
130.212 seconds. The aggregate metered cost was 4.17× native or
4.29× using just the first metered pass against the native means.
This is the cost of acquiring the reports. Replaying saved reports
does not run the guest again. The [direct comparison](DISPATCH.md#measurement-cost-and-raw-estimates)
has its own native baseline and a different set of inputs.

| Installed reading | Time within 1.30× of 1,660 | Median | Worst | Ratio within 1.30× of 830 | Agreed order of 732 | Clear order of 446 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Milan | 444 | 1.505 | 62.63 | 472 | 632 | 422 |
| Affine, held out | 889 | 1.275 | 38.96 | 468 | 632 | 422 |
| Projection, held out | 933 | 1.258 | 40.03 | 520 | 638 | 422 |
| Projection, final fit | 958 | 1.249 | 40.53 | 521 | 638 | 422 |

The final fit used these native labels with Writeback counters.
Use the held-out rows for comparisons between models. The ordinary
reports gave projections within 1% of one another in 1,634 cases
under the held-out clocks. Large errors can be highly repeatable.

| Installed reading | CPU | Missed timeout | False timeout | Both ends of 1,130 | Submissions of 1,698 | Exact split sets of 71 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Milan | 0 and 2 | 640 | 31 | 572 | 1,516 | 17 |
| Affine, held out | 0 | 279 | 121 | 841 | 1,559 | 26 |
| Affine, held out | 2 | 280 | 121 | 840 | 1,559 | 26 |
| Projection, held out | 0 | 255 | 118 | 872 | 1,569 | 29 |
| Projection, held out | 2 | 256 | 118 | 871 | 1,569 | 29 |
| Projection, final fit | 0 and 2 | 249 | 109 | 882 | 1,570 | 30 |

Both error columns use 12,894 settled case/deadline decisions.
The installed projection under the held-out clocks chose the
fastest of four builds on 221 of 415 inputs. The worst choice, on
`visitset/65536/16777216`, took 23.00× the time of the fastest
build. This cost is different from the error in predicting the
duration of a particular build.

The worst individual prediction was the [single-byte reader](READCALLS.md)
on 131,089 input bits. On CPU 2 the two later native readings averaged
96.597 ms. The installed Milan estimate was 1.542 ms and the held-out
worker projection was 2.413 ms. Writeback's projection with the same
held-out clock was 84.252 ms. The installed report counted 3,984,603
instructions, slightly more than the 3,948,371 in the direct run. The
extra instructions do not capture the work of roughly 131,000 system
calls. The projection cannot recreate work the client did not measure.

As a sensitivity check we repeated the 24 folds using the installed
first reports for the fit as well as evaluation. We kept the model,
starting rule, loss and stopping criteria unchanged. This put 921 times
and 519 ratios within 1.30×. The reader was still off by a factor of
38.87. None of the fitted values from this check enter the live clock.

## Reproduce

From the Durante root run the following commands. The fit requires
NumPy. Both measurement and saved-report inference work with
`python3 -B -S`.

```sh
OPENBLAS_NUM_THREADS=1 python3 -B -m experiments.locality.trial_projection > projection.json
python3 -B -m experiments.locality.trial_view --installed installed.html
python3 -B -m experiments.locality.trial_view --dispatch comparison.html
python3 -B -m unittest experiments.locality.test_{worker_clock,trial_projection,trial_startup,trial_run,trial_submissions}
```

The JSON has separate `installed` and `paired` results. The HTML
views use the **final** conversion. The installed view uses new
same-server votes for the [PR worker](PR_RUNTIME.md), and the
Dispatch view uses the [original votes](UNSEEN.md). Keep the two
sets of native decisions separate.

For a comparison using actual installations, build
`go build -o /path/to/durante-reference ./cmd/durante-reference`
in Aonohako. In Durante set `DURANTE_TEST_REFERENCE` to the resulting
absolute path before running `test_worker_clock`. The integration test
feeds 1,773 complete archived work reports to that binary, once without
a deadline and at five different limits, checking the entire JSON result.
The separate [counter export](trial_counters.py) checks arithmetic for
experimental clients without creating installation evidence.
