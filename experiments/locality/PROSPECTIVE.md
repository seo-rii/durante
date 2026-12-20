# Three new problems on the installed worker

**Keep the public worker conversion and the native verdict.** The
[sparse correction](SPARSE.md) fixed 21 historical decisions and
introduced nine errors per CPU. On the new problems it changed none
of the 558 settled decisions. Both clocks missed the same six timeouts
and predicted three extra ones. A first native execution made seven
errors on CPU 0 and three on CPU 2.

## What was fixed in advance

We [recorded the two clocks and the request digest](https://github.com/seo-rii/durante/commit/a5e5409bddccc36494b64cada673778aed87dc56)
before collecting the new worker times. Both predictions use the same
first ordinary v15r1 measurement on each CPU. No problem, compiler,
input or deadline selects a price. Neither the three new problems nor
the [earlier transfer problems](UNSEEN.md) enter the fit. Results for
the earlier problems were known when we designed the correction.

There are six inputs per problem and four builds per input. Each method
has a C++20 build with GCC and a Rust build. The programs generate data
from the registered input parameters. Their execution times include
generation. A separate Python implementation supplies the expected
output. Each registration includes tests against smaller examples.

| Problem | Methods | Sizes | Input contrast |
| --- | --- | --- | --- |
| [Mutually reachable ordered pairs](districts.py) | Iterative Kosaraju and Tarjan | 2,048, 16,384, 65,536 vertices | Three outgoing edges per vertex within a group of 32 or anywhere in the graph |
| [Twice the convex hull area](hullarea.py) | Monotone chain and Graham scan | 1,024, 8,192, 65,536 points | The same random keys mapped onto a grid or a parabola |
| [Compressed size and sum of run ends](runlength.py) | Scalar and eight-byte scans | 4,096, 65,536, 1,048,576 bytes | Long runs or frequent changes |

The [registration check](trial_prospective.py) tests disjoint problem
names and binary digests before applying the worker input restrictions.
It covers 64 registered problems and 256 executables. The worker viewer
includes 55 calibration problems and the two groups of three. All 12
new binaries and all 18 new inputs ran on the worker.

## Decisions and CPU time

The [installed worker procedure](V15R1.md#what-the-comparison-measures)
gives 3,456 native executions on CPUs 0 and 2. Each case runs three times
per CPU at each power of two from 2 through 256 ms. The first vote is
the baseline. The other four votes across the CPUs must agree. We
excluded 18 of 576 decisions with split votes. For time comparisons
we average the last two native readings on each CPU at 256 ms.
Deadline decisions use the actual votes at that deadline.

| New problem | Settled limits | Missed timeouts | False timeouts | Public time within 1.30× on CPUs 0 and 2 |
| --- | ---: | ---: | ---: | ---: |
| Directed components | 183 | 2 | 0 | 18 / 24 |
| Convex hull | 186 | 2 | 0 | 19 / 24 |
| Run-length encoding | 189 | 2 | 3 | 21 / 24 |

Both conversions gave the same nine errors on each CPU. For example,
both Rust graph methods timed out on the largest unrestricted graph,
Kosaraju at 16 ms and Tarjan at 8 ms. On the largest noisy byte stream
at 8 ms, both Rust predictions missed a timeout and both GCC predictions
gave a false timeout. Moving every prediction in the same direction
would still leave errors.

The error factor is the larger of predicted divided by native time
and its reciprocal. Take the worse CPU per case. An order is clear
when both native gaps are at least 1.25× in the same direction.

| Group and clock | Within 1.30× | Median factor | p95 | Worst | Method ratios within 1.30× | Clear orders correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| New, public | 58 / 72 | 1.157 | 2.080 | 2.473 | 34 / 36 | 10 / 10 |
| New, sparse | 58 / 72 | 1.162 | 2.126 | 2.501 | 34 / 36 | 10 / 10 |
| Earlier, public | 65 / 72 | 1.123 | 1.384 | 1.496 | 29 / 36 | 15 / 16 |
| Earlier, sparse | 63 / 72 | 1.112 | 1.410 | 1.521 | 30 / 36 | 15 / 16 |

A whole submission passes only if its build passes every input.
Both clocks reproduced 87 of 93 settled submissions on each CPU
and one of three exact passing sets where some builds passed and
others timed out. The first native runs reproduced 89 and 92
submissions. On the earlier problems, both clocks got 550 of 562
settled decisions, 89 of 95 submissions and two of four passing
sets right on each CPU.

The 288 ordinary measurements consumed 21.212 CPU seconds. The
corresponding two native readings per case and CPU used 1.648 seconds.
That is **12.87×** as much CPU to collect the counters. Converting a
saved report for another limit requires no additional measurement.
All four public projections were within 1% of each other on 69 of
72 cases. Repeatability alone does not establish timing accuracy.

## Checking the largest errors

After scoring, we repeated all 72 cases with the same registered
worker on CPUs 1 and 3. The [recheck](trial_recheck.py) interleaves
four native and two measured executions per case and CPU at a 20 s
limit, starting the paired methods in opposite orders. Compare each
first public prediction with the median of its four native readings.
These 864 executions supply a separate timing check. They contribute
no deadline votes or fitted coefficients. All times below are in ms.

| 65,536 elements | Prediction 0 / 2 | Native 0 / 2 | Prediction 1 / 3 | Native 1 / 3 |
| --- | ---: | ---: | ---: | ---: |
| Unrestricted graph, Rust Kosaraju | 13.11 / 13.10 | 30.32 / 32.40 | 13.11 / 13.11 | 31.32 / 31.91 |
| Unrestricted graph, GCC Kosaraju | 17.21 / 17.20 | 33.85 / 41.58 | 17.21 / 17.21 | 32.34 / 33.87 |
| Unrestricted graph, Rust Tarjan | 6.13 / 6.14 | 11.44 / 13.96 | 6.14 / 6.14 | 11.66 / 11.57 |
| Grid, GCC Graham scan | 8.31 / 8.31 | 17.28 / 10.52 | 8.31 / 8.32 | 10.73 / 9.70 |

On CPU 0, widening the Rust Kosaraju graph changed the instruction
count from 44.25 to 45.23 million and the prediction from 12.42 to
13.11 ms. Native time rose from 14.78 to 30.32 ms. The unrestricted
graph stayed more than twice as expensive as predicted on both
additional CPUs. All four grid builds came within 1.30× on the recheck.
The CPUs share one host and the two schedules use different native
summaries, so the grid result does not isolate a cause.

The recheck placed 60 of 72 timings within 1.30× and preserved all ten
clear orders. Across both schedules, 55 cases stayed within 1.30× and
nine fell outside the band both times.

In a [separate Rust control](SCC_LAYOUT.md), renumbering the same
local graph while preserving both search orders raised the native
median by 30% to 43% at 65,536 vertices. The estimate rose by at most
3%. The gap persisted with a contiguous transpose.

## Replay

Run from the Durante checkout. These commands read local archives.
Choose a new path for the self-contained Korean viewer.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_prospective > clocks.json
python3 -B -m experiments.locality.trial_recheck --prospective > repeat.json
python3 -B -m experiments.locality.trial_view --sparse worker-comparison.html
python3 -B -m experiments.locality.trial_prospective --reports > prospective.jsonl
python3 -BS experiments/locality/default_model.py --report - --jsonl --limit-ms 32 < prospective.jsonl
```

The [Aonohako simulator](https://github.com/seo-rii/aonohako/commit/ed496702f7b6024a5472af53621791581cbbd19e)
reproduced the Python JSONL bytes for the 288 new reports with no limit,
each power of two from 1 to 2,048 ms and the maximum unsigned 64-bit
limit. The standalone commands apply the public prices. Use the first
command above for the comparison with the experimental correction.

To exercise version changes within a single stream, set
`DURANTE_TEST_REFERENCE` to the built Aonohako `durante-reference`
binary and run `python3 -B -m unittest experiments.locality.test_worker_clock`.
The test alternates 288 earlier v15 reports with all 288 prospective
v15r1 reports and compares every output byte at the eight deadlines,
with no limit and at the maximum unsigned 64-bit limit.

To repeat collection, use the [v15r1 installation](V15R1.md#reproduce-the-installation-and-schedules)
and prepare the packet file with `--group prospective`. On each of
CPUs 0 and 2 pass the same file to `capture_long.sh` with
`--v15r1-prospective-native` and then `--v15r1-prospective`, using
separate output directories. The additional timing check uses
`long_worker.py --capture-languages forward` on CPU 1 and
`--capture-languages reverse` on CPU 3 in the same container setup.
Keep new measurements separate from the pinned archives.
