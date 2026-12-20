# Do integer memory operands help the ordinary motion sample?

## Protocol before measuring drift and coverage

The [motion experiment](PAIRED_UPDATES.md) had nine submission
errors on rainfall and credits. We inspected the generated code.
Some reads took place inside a subtraction and some stores used an
in-place addition. These two problems and the original keyslots
examples now count as development inputs.

Freeze the [integer operand change](https://github.com/seo-rii/durante/commit/95113f784b11e6fc457cfc5f4ff3dfa11026d62a)
before collecting new timings. Compare it to the motion client.
The change admits register and memory forms of the binary integer
instructions ADD, ADC, SUB, SBB, AND, OR and XOR. An in-place update
counts only as a store and requires a separate earlier read. Reuse
the same callback, distance bands, recent lines, time conversion
and defaults on every program. The worker installation stays fixed.
The direct runs are diagnostic. Only the native worker supplies
reference verdicts.

| Library | SHA-256 |
| --- | --- |
| Motion | `95dd94838ca2ac4a50a2a5c8f93a23ac538bbd41674777610f75a8d0d337d712` |
| With integer memory operands | `6506c9eeec0dc9aa626a9ec7206004023bc8313b9b905852335837b80f1024df` |

Use [two new problems](trial_operands.py), each with two methods,
two compilers, four sizes and two access distributions.

* [Drift](drift.py) moves one robot per tick. Sum the Manhattan
  distance of the robot that just moved. Compare ordinary coordinates
  with the sum and difference of the coordinates. Each group of 64
  moves may stay within a cluster of robots or visit the entire set.
* [Coverage](coverage.py) counts time slots covered by at least a
  given number of half-open intervals. Compare a dense difference
  array with a sweep of sorted endpoints. Interval starts can be
  clustered in one quarter of the horizon or distributed throughout.

Reject any repeated binary, case or input from the previous 2,370
cases. Keep both problems even if a compiler emits no matching code.
Report the median and p95 timing factors for each problem, the counts
within 1.30×, the number of corrected and newly wrong deadlines and
the CPU cost of the measurement itself. Do not tune a price, feature,
schedule or threshold after observing the new results.

Use the [same voting and scoring rules](PAIRED_UPDATES.md#tests-of-transfer).
The original eight limits double from 2 to 256 ms. Run the worker on
CPUs 0 and 2 and the two direct clients on CPUs 1 and 3. Compare
the new problems separately from development. Recheck all earlier
2,084 direct cases, using worker references for 1,924. Reuse both
[recordings of the selected deadlines](WINDOWS.md) separately
and together. Keep their decisions out of the original grid.

## Results

**Keep native judging enabled.** The extension corrected six
submission errors on the problems that prompted it. It left all
eight submission errors on the two new problems. The
[plan](https://github.com/seo-rii/durante/commit/499e4d7a5f4494da14f90dad7066b90ccbc59379)
predates both new measurements.

### Development inputs

All four predictions had to be wrong to count as an error. Exclude
mixed native decisions. Compare motion and the integer extension
under the same clock.

| Problems | Submission errors | Input errors | Within 1.30× | Metered CPU seconds |
| --- | ---: | ---: | ---: | ---: |
| Keyslots | 0 → 0 of 31 | 9 → 9 of 310 | 18 → 18 of 40 | 14.755 → 14.730 |
| Rainfall and credits | 9 → 3 of 58 | 28 → 16 of 493 | 33 → 47 of 64 | 23.230 → 22.966 |

With the extension, rainfall and credits gained 17 correct input
decisions and lost five. All five losses were false timeouts at 8 ms.
Four were the GCC credits builds at 32,768 accounts. The other was
the packed GCC rainfall build with cyclic visits to 262,144 stations.
None changed a settled passing submission into a timeout.

At 1,048,576 stations the split Rust rainfall build took 15.07 ms
for cyclic visits and 47.23 ms for random visits. The two clients
both predicted 10.40 ms for cyclic visits. The random prediction
rose from 10.40 to 22.12 ms. That recovered a timeout at 16 ms
while still underestimating the runtime by more than a factor of two.

### Two new problems

The worker contributed 3,072 native runs and 256 installed reports.
The direct comparison added 1,536 runs including the native controls.
All three estimates had the same deadline counts and numbers within
1.30×. All errors in this table were missed timeouts.

| Problem | Within 1.30× | Input errors | Mixed inputs | Submission errors | Mixed submissions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Drift | 19 / 32 | 16 / 248 | 8 | 7 / 29 | 3 |
| Coverage | 21 / 32 | 9 / 253 | 3 | 1 / 30 | 2 |

| Problem | Clock | Median timing factor | 95th percentile |
| --- | --- | ---: | ---: |
| Drift | Installed | 1.221 | 6.806 |
| Drift | Motion | 1.224 | 6.822 |
| Drift | Integer operands | 1.224 | 6.822 |
| Coverage | Installed | 1.109 | 1.589 |
| Coverage | Motion | 1.111 | 1.597 |
| Coverage | Integer operands | 1.111 | 1.590 |

The extension used 26.029 CPU seconds against 25.601 for motion,
up 1.67%. It used less on 30 of the 64 inputs. Keep both the
improvements on the development inputs and the lack of a gain
here visible when comparing the clients.

### Why changing the clock alone cannot fix drift

After scoring, we [compared 84 pairs](trial_operand_order.py) with
the same executable and size across all five problems. Each input
had four later native worker runs at 256 ms, plus four native runs
before and four after the client pair on each of CPUs 1 and 3.
The table uses the four worker runs for the mean. The last column
divides the fastest random run by the slowest local run using all
20 observations of each input.

| Drift at 1,048,576 robots | Native local ms | Native random ms | Extension local ms | Extension random ms | Smallest native ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| GCC Cartesian | 17.54 | 46.86 | 6.33 | 6.04 | 0.87 |
| GCC diagonal | 18.88 | 43.74 | 6.67 | 6.41 | 0.52 |
| Rust Cartesian | 19.09 | 46.76 | 12.24 | 11.92 | 1.10 |
| Rust diagonal | 17.41 | 45.03 | 12.44 | 12.10 | 1.88 |

On every build random visits took longer on average within each
of the six groups. All four estimates for random visits were below
all four for local visits on each client. The native means differ
by more than 1.30², so the acceptable intervals are disjoint.
Any nondecreasing conversion of those predictions must miss at
least one input in each pair. Only the Rust diagonal build clears
that threshold even for the closest individual timings.

We also decoded the loop tails in the registered binaries. The
[client](https://github.com/seo-rii/durante/blob/95113f784b11e6fc457cfc5f4ff3dfa11026d62a/client/durante.c)
expects an ordinary read count before testing two updates. These
blocks carry an extra compute cost in the high bits. At the start
of the random path's update block the read words are `0x43500002`,
`0x42a00001`, `0x44200003` and `0x43c00003` in table order. None
passes that check. Applying the pair matcher alone finds both
addresses only on GCC Cartesian and Rust diagonal.

Even a recovered address leaves a sampling problem. A group of
64 local visits occupies 3,266, 3,778, 3,328 or 3,520 instructions
in the respective inner loops. Ordinary sample targets are 3,584
to 4,607 instructions apart. On three builds even the shortest
ordinary gap exceeds a group. These observations suggest what
to measure next. They do not count hardware cache misses.

### Earlier inputs

The [historical replay](trial_operand_score.py) uses 92,352 native
worker runs, 7,696 installed reports and all 18,592 direct launches.
The latter include 160 additional cases outside the worker subset.
For these 2,084 cases, metered runs used 892.648 seconds for motion
and 892.900 for the extension, a difference of +0.03%.

| Original grids | Settled | Mixed | Installed errors | Motion errors | Extension errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original 61 problems | 1,886 | 66 | 57 | 55 | 55 |
| Branch layout | 29 | 3 | 5 | 2 | 2 |
| Nearest XOR | 30 | 2 | 1 | 1 | 1 |
| Linehaul, suffix order and room keys | 93 | 3 | 7 | 7 | 7 |

No input or submission went from four right to four wrong or vice
versa between the direct clients. On nearest XOR one input went
from one correct prediction to zero. On the original 61 problems
the number of timings within 1.30× rose from 1,375 to 1,378.

The [selected limits](WINDOWS.md) contributed another 53,136 native
launches across two independent recordings. Both clients missed
73 of the targeted decisions in each recording. Requiring eight
consistent votes on the same input left 67 misses among 83 settled
targets, 43 among 275 other settled builds and none on 192 controls.
These comparisons are separate from the original limits.

## Replay

Run from the repository root. Open the HTML file locally to compare
the native votes, execution times and predictions. The CSV includes
all pages of the filtered list and the original votes.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_operands \
    experiments.locality.test_trial_operand_score experiments.locality.test_trial_operand_order \
    experiments.locality.test_operand_view experiments.locality.test_trial_counters
python3 -B -m experiments.locality.trial_operand_score > operands.json
python3 -B -m experiments.locality.trial_operand_score --history > earlier.json
python3 -B -m experiments.locality.trial_operand_order > order.json
python3 -B -m experiments.locality.trial_counters row-operands > operand-counters.jsonl
python3 -B -m experiments.locality.operand_view > operands.html
```

For an independent direct capture use `trial_operands --cohort` with
the selected input group and new output path. For example, with
absolute paths to the registered binaries, run the following on
a host where CPU 1 is available. Repeat on CPU 3 with a separate
output file.

```sh
python3 -B -m experiments.locality.trial_operands --cohort operands --cpu 1 \
    --drrun "$DRRUN" --base "$MOTION" --plus "$INTEGER" --capture operands-cpu1.json.gz
```
