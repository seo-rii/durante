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
