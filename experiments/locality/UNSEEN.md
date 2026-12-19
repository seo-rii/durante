# Three new problems for the fixed worker clock

The [Dispatch client](DISPATCH.md) and the
[worker projection](PROJECTION.md) were fixed before measuring any
of these programs. No coefficients, counters or cutoffs are selected
by language or problem. The inputs do not contribute to the fit.

## Population

Each problem has two methods in C++ and Rust. Each of the four
executables consumes the same six inputs. Independent Python code
generates the expected output. Across 18 problem inputs this gives
72 executable/input combinations and 36 same-language method pairs.

| Problem | Work | Competing methods | Input sizes | Input change |
| --- | --- | --- | --- | --- |
| [midrank](midrank.py) | Lower median | Sort or select | 8,192, 65,536, 524,288 | Full-width or four-bit keys |
| [routecost](routecost.py) | Sum of shortest distances from vertex zero | Heap or Dial buckets | 2,048, 16,384, 65,536 | Short or global jumps around a ring |
| [windowmax](windowmax.py) | Sum of maxima of 257-element windows | Deque or block scans | 4,096, 65,536, 1,048,576 | Rising runs or full-width random values |

The sample identities include hashes of all 12 executables, raw
input and exact output. The Aonohako request manifest has fingerprint
`b683dc2eae08446dbf26e03acdd6584cc20fb42d8bd05918a89205518ba2bee2`.
Tests check that neither the problem names nor the executables occur
in the 55 calibration or two density problems.

## Protocol

* On each of CPUs 0 and 2, run eight native trials and two trials
  of each client. The comparison here is the original bare v15
  control against Dispatch. The [historical pair](DISPATCH.md)
  compares Short against Dispatch.
* Use the registered Aonohako v15 server, original runtime and
  kernel `6.1.0-59-cloud-amd64` for the native worker schedule.
  This keeps the evaluation independent of the
  [runtime package change](PR_RUNTIME.md).
* For each case and CPU limit from 2 through 256 ms in powers of two,
  obtain three native worker decisions per CPU. Reserve the first
  for comparison. Only the four later votes determine whether a
  deadline is settled.
* For a time target, require six completions at 256 ms, then compare
  the first readings with the mean of the two later readings on each
  CPU. Report the worse factor across the two CPUs. Censored durations
  still contribute to the decision table. Exclude incomplete groups
  from four-way selection.

## Worker measurements

The workers completed all 3,456 requests. The four later votes
agreed on 438 finishes and 120 timeouts. The remaining 18 of 576
case/deadline combinations had mixed votes. Among the 558 settled
decisions, the first native run disagreed three times on CPU 0 and
twice on CPU 2. At 256 ms, all 72 cases finished on all six runs.

The [#342 worker replay](PR_RUNTIME.md#why-the-deadline-error-count-changed)
collected fresh votes and installed v15 reports on the same cases.
All 548 case/limit combinations settled in both runs had identical
labels. The following tables retain the original 558 settled results.

## First prediction on each CPU

The 1,728 direct launches include 1,152 native executions and 288 for
each client. The two time columns compare against the later worker
measurements, taking the larger error factor across the CPUs. A method
ratio is the time of one method divided by the time of the other, with
the input and compiler held fixed. Both predicted orders must agree
with the common native winner. The 14 clear pairs had a native gap of
at least 1.25× on each CPU.

| Reading | Time within 1.30× of 72 | Median factor | Worst | Ratio within 1.30× of 36 | Order of 32 | Clear order of 14 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First worker run | 67 | 1.088 | 1.674 | 33 | 24 | 14 |
| Bare v15, Milan | 3 | 1.638 | 2.502 | 31 | 28 | 13 |
| Bare v15, worker projection | 55 | 1.163 | 1.887 | 30 | 28 | 13 |
| Dispatch, Milan | 4 | 1.637 | 2.497 | 31 | 26 | 13 |
| Dispatch, affine | 56 | 1.155 | 2.042 | 30 | 26 | 13 |
| Dispatch, worker projection | 57 | 1.160 | 1.887 | 29 | 26 | 13 |

The projection reduced absolute errors against the worker but lost
two ratios within 1.30× relative to the Dispatch Milan reading. Across
the four projections per case, the largest ratio between estimates
was 1.032. That spread measures repeatability only.

| Reading | CPU | Missed timeout | False timeout | Correct of 558 | Sole finisher of 14 |
| --- | --- | ---: | ---: | ---: | ---: |
| First worker run | 0 | 2 | 1 | 555 | 11 |
| First worker run | 2 | 0 | 2 | 556 | 13 |
| Bare v15, Milan | 0 and 2 | 38 | 0 | 520 | 3 |
| Bare v15, worker projection | 0 and 2 | 5 | 1 | 552 | 10 |
| Dispatch, Milan | 0 and 2 | 38 | 0 | 520 | 3 |
| Dispatch, affine | 0 and 2 | 8 | 1 | 549 | 7 |
| Dispatch, worker projection | 0 and 2 | 5 | 1 | 552 | 9 |

The last column counts pairs at a given limit where exactly one
method finished and both predictions were correct. There were 14
such opportunities, coincidentally the same count as the clear
time gaps. A pair can have a clear gap and still finish together
at every deadline on the grid.

For 64 cases the grid included a settled timeout below a settled
finish. Dispatch with the worker projection got both adjacent
settled limits right for 59 cases. Milan got 26 right and the first
native readings got 61 and 62 right.

Under the [whole-submission rule](PROJECTION.md), the worker
projection got 88 of 93 settled decisions right on Dispatch and
89 on bare v15. The five Dispatch errors all missed timeouts.
Only three of the 22 fully settled problem/limit combinations had
both passing and failing submissions. Both projected clients
identified the complete set of passing builds in one of those
three. Both first native runs identified it in all three.

### A wrong choice on a rising window

For the rising 1,048,576-element input in `windowmax`, the C++ deque
finished in 11.258 and 12.373 ms on CPUs 0 and 2, averaging the two
later readings on each. Block scans took 15.496 and 20.578 ms.
Dispatch projected **14.471 ms for the deque and 13.489 ms for the
blocks** on both CPUs. The original client also reversed this pair.
The experiment retained the prediction and the global parameters.

When choosing among **all four builds**, the projected Dispatch
winner was fastest on both CPUs for 6 of the 18 inputs. It came
within 10% for 15 and within 25% for 17. The worst choice on this
same rising input cost 1.663× the fastest build. After adding all
six inputs of each problem, the predicted winner was fastest for
only one of the three problems. All three choices were within 17%
of the fastest total. A single timing threshold misses these costs.

## Replay

From the Durante root, use Python 3.11 or later. The projection
command also evaluates the historical fits and requires NumPy.
Read `unseen_control` for the bare client and `unseen` for Dispatch.
The viewer uses the final frozen clock for its Dispatch comparisons.

```sh
python3 -B -m experiments.locality.trial_replay --unseen > direct.json
python3 -B -m experiments.locality.trial_limits --unseen > decisions.json
python3 -B -m experiments.locality.trial_worker --unseen > worker.json
OPENBLAS_NUM_THREADS=1 python3 -B -m experiments.locality.trial_projection > projection.json
python3 -B -m experiments.locality.trial_view --dispatch comparison.html
```

To repeat an acquisition, build the two registered bare clients in
equal-length paths and use the original registered runtime. Write new
results outside the repository. The worker script takes the worker
source tree, matching installation, local runtime image, CPU, new
output directory, action and request stream.

```sh
python3 -B -m experiments.locality.trial_limits --unseen --prepare "$OUT/requests.jsonl.gz"
for cpu in 0 2; do
  taskset -c "$cpu" bash experiments/locality/capture_long.sh \
    "$WORKER" "$INSTALL" "$IMAGE" "$cpu" "$OUT/worker-$cpu" \
    --unseen-limits "$OUT/requests.jsonl.gz"
done
for name in midrank routecost windowmax; do
  taskset -c 0,2 python3 -B -m "experiments.locality.$name" \
    --capture "$OUT/$name.json.gz" --drrun "$DR" --base "$CONTROL" --plus "$DISPATCH"
done
```
