# Comparing a single meter reading to a real CPU

The comparison unit is a complete program with a fixed input, including
process startup, I/O, allocation and cleanup. For each input we want
to see which solution wins, by how much, and whether a change of data
alone creates a large slowdown. This is a local diagnostic of one device.
The client sees ordinary machine code. All scores use the original v15
prices. No source name, input label, compiler option or per-problem
multiplier enters the cost model.

For one trusted program and known answers, use the [local measurement
command](TRIAL_RUN.md). For an offline comparison across programs, see
the [replay guide](TRIAL_REPLAY.md#replaying-one-candidate-across-studies).
The [worker checks](TRIAL_LIMITS.md#later-worker-batches) compare these
estimates with native limits and the packaged v15 client.

[Relay](RELAY.md), [unroll](UNROLL.md), [scan](SCAN.md),
[lookup](LOOKUP.md), [streak](STREAK.md), [products](PRODUCTS.md),
[lead](LEAD.md), [pitch](PITCH.md) and [frontier](FRONTIER.md)
share the [four-build schedule](walk_measure.py). The first three used
earlier candidates. Each archive keeps the identities it originally
measured. Replaying a later change on any of these inputs is development
evidence. For a fresh test of a change, freeze it before collecting
a new family.

## Protocol

* Register source and ELF digests, exact commands and all stdin and
  answer digests. Check each executable against the generated answer.
  Independent tests check the construction and oracle.
* Pin one process at a time to logical CPU 0 and then 2 on the same
  host with address randomization enabled. The two cores share a
  machine and may share sources of noise. They are two checks of
  transfer, not two independent machines.
* For each input run the four builds together in eight rounds. Use
  the four cyclic relabelings of 0, 1, 3, 2 and their reverses. Each
  position and each ordered neighboring pair occurs twice. Shift the
  input list by one each round. After the native runs make two passes
  over all combinations using both clients with the live clock. Swap
  which client runs first on the second pass. Reverse each phase on
  the second CPU. Each ELF/input thus has 16 native and 8 metered
  executions in the archive.
* Use child user + system CPU time from `wait4`. In later trials the
  [C timer](TRIAL_CLOCK.md) isolates that measurement from the size of
  the collector. Check exit, output digest, live clock against final
  counters and report eligibility.
  The two clients are untagged builds made with the same compiler.
  The control corresponds to the v15 source before the experiment.
  Only the production build carries worker provenance. No experimental
  client qualifies for judging from these results.
* Use the **first** estimate on each CPU for accuracy. Keep the second
  to quantify repeatability and include both in client execution cost.
  Compare native medians of eight samples on each core separately.
  For the comparison of a single CPU reading with a single estimate,
  reserve the first native reading too and use the other seven as the
  target for both. This target can change the set of agreed orders.
* For time or ratio x with native reference y, require both x/y and
  y/x ≤ 1.30 on **each** core. This is a symmetric factor. A ratio is
  the time of the second case divided by the time of the first.
  A stable order requires disjoint ranges of all eight native samples
  in the same direction on each core. An agreed order only requires
  that the two medians pick the same winner.
* At the 2× or 4× threshold the categories are first slower, second
  slower and neither. Report detected slowdowns and pairs kept below
  threshold separately. Drop disagreements between native classifications
  from both denominators. Require the right category on both cores.

## Reproduce

From the Durante root substitute the study name for `lookup` as needed.
The same commands work for [edit distance](EDITS.md), [increasing
subsequences](TAILS.md) and the [working set control](SEASONS.md)
using `edits`, `tails` and `seasons`. The control compares four inputs
to one executable in the four build positions.

Use `junctions`, `substrings`, `choices` and `bilinear` for the
[Traversal](TRAVERSAL.md) applications. The `barriers` and `columns`
controls isolate the range check and the distance between reads.
Each uses one assembly executable, four treatment positions and
the same native and metered schedule.

Use `screens` and `tickets` for the [Layout](LAYOUT.md) applications.
Both use the ordinary four builds. The [filter](SCREENS.md) varies
row alignment and the [queries](TICKETS.md) vary access order.

The [Address](ADDRESS.md) checks use `merges` and `plots`. Run them
separately to inspect the two algorithms on each input. The
[repeated-run comparison](STABILITY.md) also checks whether all
four device readings agree with the order of four worker readings.

```sh
python3 -B -m experiments.locality.lookup > lookup-score.json
python3 -B -m unittest experiments.locality.test_lookup experiments.locality.test_walk_measure
```

The first command verifies the compressed inputs, raw runs, model,
schedule and counter contract offline before printing the scores. The
tests additionally exercise generators and independent answers. For a
new acquisition, use `--register FILE` to rebuild the manifest and
`--capture NEW_FILE --base FILE --plus FILE --drrun FILE` with the
registered builds, equal path lengths for the clients, the pinned
runtime and both required cores. Use distinct, unused destinations.
Source and command equality alone cannot ensure identical binaries
across toolchains. A mismatch should fail the check.
