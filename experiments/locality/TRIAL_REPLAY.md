# One client across programs and builds

With the [Balanced client](CANDIDATES.md) fixed, one reading picked
the faster method on both CPUs in **91 of 97** clear comparisons in
the first five new studies and **59 of 59** in three more. One native
run per CPU scored 92 and 58. The size of the difference was harder
to reproduce. Balanced detected 5 of 14 and 17 of 27 twofold method
slowdowns. The [worker trials](TRIAL_LIMITS.md) test what such gaps
mean at a common time limit.

## Replaying one candidate across studies

Each batch keeps the client it was first measured with. For a single
candidate across older and new studies, select a campaign instead.
From the Durante root run these offline checks.

```sh
python3 -B -m experiments.locality.phase_summary --writeback --brief
python3 -B -m experiments.locality.phase_replay --writeback > writeback-replay.json
python3 -B -m experiments.locality.trial_replay --arrangements > arrangements.json
python3 -B -m experiments.locality.trial_replay --challenges > challenges.json
python3 -B -m experiments.locality.trial_replay --grids > grids.json
python3 -B -m experiments.locality.trial_replay --structures > structures.json
python3 -B -m experiments.locality.trial_replay --scans > scans.json
python3 -B -m experiments.locality.trial_replay --searches > searches.json
python3 -B -m experiments.locality.trial_replay --workloads > workloads.json
python3 -B -m experiments.locality.barriers > barriers.json
python3 -B -m experiments.locality.columns > columns.json
```

The first command combines 86 earlier studies from `phase_replay` with
two new ones. Omit `--brief` for JSON. Each new problem compares
four builds of two methods. The assembly controls use one binary
apiece and have no worker votes. The campaign and batch selectors
choose recorded measurements and never enter the cost model.

| Campaign for `phase_summary` or `phase_replay` | First program batch for `trial_replay` | Control added in the summary |
| --- | --- | --- |
| [Cursors](CURSORS.md) `--cursors` | `--queries` [Ledger](LEDGER.md), [Tallies](TALLIES.md) | — |
| [Resident](RESIDENT.md) `--resident` | `--lineage` [Ancestors](ANCESTORS.md) | [Pockets](POCKETS.md), [Ribbons](RIBBONS.md) |
| [Recurrence](RECURRENCE.md) `--recurrence` | `--strings` [Edits](EDITS.md), [Tails](TAILS.md) | [Seasons](SEASONS.md) |
| [Traversal](TRAVERSAL.md) `--traversal` | `--searches` [Junctions](JUNCTIONS.md), [Substrings](SUBSTRINGS.md) and `--workloads` [Choices](CHOICES.md), [Bilinear](BILINEAR.md) | [Barriers](BARRIERS.md), [Columns](COLUMNS.md) |
| [Layout](LAYOUT.md) `--layout` | `--scans` [Screens](SCREENS.md), [Tickets](TICKETS.md) | — |
| [Address](ADDRESS.md) `--address` | `--structures` [Merges](MERGES.md), [Plots](PLOTS.md) | — |
| [Branches](BRANCHES.md) `--branches` | `--grids` and `--challenges` | [Five assembly studies](BRANCHES.md#assembly-controls) |
| [Writeback](WRITEBACK.md) `--writeback` | `--arrangements` [Brackets](BRACKETS.md), [Lanes](LANES.md) | — |

Use the [worker replay](TRIAL_LIMITS.md#later-worker-batches) to
compare the diagnostic candidate with the installed client. The
remaining tables describe the earlier Balanced experiment.

## What was fixed

The [three batches below](trial_replay.py) use the same untagged v15
control, Balanced candidate, live clock and frozen v15 prices. No
input, compiler, method or problem selects a client or scale. Both
clients are for diagnostics only. [Registration](walk_measure.py) binds
source, command, executable, stdin and expected answer. Replay checks
the capture fingerprints, client and host identities, launch order,
output digests and prices computed from the counters.

* **Development** reuses 1,244 cases from the [eleven earlier
  studies](TRIALS.md). The replay collected 9,952 new metered runs in
  the original order and paired them with archived native observations.
  These problems informed the design.
* **Transfer** covers [string matches](BORDER.md), [decimal
  parsing](DIGITS.md), [inversions](RANKING.md), [connected
  cells](ISLANDS.md) and [range minima](RANGE_MIN.md). The 90 inputs
  give 360 executable/input cases and 8,640 original launches.
* **Extension** adds [convolution](ECHO.md), [optimal file
  merging](BUNDLES.md) and [graph reachability](CLOSURE.md). Its 36
  inputs give 144 cases and 3,456 launches. The first graph capture
  stopped on a killed Rust search process. The archive contains a
  complete rerun of that study under the same protocol.

Both new sets used the [four-build schedule](TRIALS.md) after fixing
Balanced. For every input, pair the two methods within each build
family. Separately pair GCC with Clang or Rust for the same algorithm.
The Rust comparison includes a language and runtime change. Input
pairs vary one registered dimension with the executable fixed. Count
each pair once per study. Cases recur in multiple pairs, and logical
CPUs 0 and 2 share an EPYC 7B12 host. Further changes informed by these
observations need a fresh transfer test.

## A single run against later CPU times

Use the [C timer](TRIAL_CLOCK.md) for the native references below.
It measures the child's user and system CPU time. On each CPU compare
the first native reading and first estimate to the same median of
later native runs. For the two new sets there are seven later runs.
Use the worse symmetric factor across CPUs for time and ratio errors.
The factor for two positive values is the larger divided by the smaller.

| Cases | One CPU run within 1.30× | Control within 1.30× | Balanced within 1.30× | Balanced median | Balanced p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 1,006 / 1,244 | 388 / 1,244 | 743 / 1,244 | 1.245 | 1.864 |
| Transfer | 266 / 360 | 145 / 360 | 145 / 360 | 1.379 | 2.077 |
| Extension | 123 / 144 | 92 / 144 | 92 / 144 | 1.249 | 1.625 |

Each cell below gives hits for **one CPU run / control / Balanced**,
then the denominator. Order requires an agreed winner by at least
1.25× on each reference CPU. Ratio uses every pair and tests whether
the observed B/A is within 1.30× of the reference B/A. Detection
requires a gap of at least 2× in the correct direction. All three
tests require both first readings to pass on their respective CPUs.

| Cases | Change | Order | Ratio | Detected ≥2× |
| --- | --- | ---: | ---: | ---: |
| Development | Method | 306 / 242 / 289 of 313 | 508 / 208 / 383 of 626 | 113 / 57 / 93 of 122 |
| Development | Input | 536 / 476 / 539 of 550 | 1,077 / 913 / 1,091 of 1,432 | 232 / 110 / 223 of 257 |
| Transfer | Method | 92 / 91 / 91 of 97 | 118 / 103 / 103 of 180 | 7 / 5 / 5 of 14 |
| Transfer | Input | 366 / 371 / 371 of 380 | 382 / 407 / 408 of 612 | 146 / 140 / 141 of 173 |
| Transfer | Build | 23 / 17 / 17 of 27 | 123 / 134 / 133 of 180 | None qualified |
| Extension | Method | 58 / 59 / 59 of 59 | 58 / 42 / 42 of 72 | 21 / 17 / 17 of 27 |
| Extension | Input | 143 / 143 / 143 of 143 | 162 / 185 / 186 of 228 | 38 / 25 / 25 of 47 |
| Extension | Build | 53 / 40 / 40 of 53 | 60 / 41 / 41 of 72 | 4 / 8 / 7 of 8 |

Range minima account for five of the six missed transfer method
orders. Decimal parsing contributes no method pair above the 1.25×
threshold. In convolution the meter missed all 12 FFT compiler
orders and got all 12 direct compiler orders right. This accounts
for 12 of the 13 missed extension build orders.

## Sensitivity and cost

Rotate which of the eight native rounds is held out, leaving both
metered passes in place. Balanced got 84–91 transfer method orders
right out of 89–97 eligible, and 59 extension orders out of 59–61.
Its method ratio counts ranged from 96 to 106 of 180 and 41 to 45
of 72. These are sensitivity checks on the same observations.
Within a case and CPU, the p95 factor between Balanced estimates
was 1.0033 for development, 1.0027 for transfer and 1.0058 for
extension. A repeat can reproduce the same error.

The original Python launches charged the child for collector setup.
Against those references Balanced was within 1.30× on 852 development
and 81 transfer cases. Replacing the native times changed both counts
and the set of clear winners. The metered observations stay fixed,
including their original launch costs. Use the extension for overhead
because all three arms there used the same C timer. Average repeats
per case and CPU, then sum over 288 case/CPU combinations. Native
used 3.073 CPU seconds, control 27.306 and Balanced 28.092. Balanced
cost 9.14× native and 1.029× control on this mix of short programs.

## Offline replay

From the Durante root, the first three commands produce the tables'
reference sets. The last two preserve the original Python references.
Use `aggregate.plus.held_absolute` for the held-out times. The separate
`absolute` field uses all native rounds for its median.

```sh
python3 -B -m experiments.locality.trial_clock development > development.json
python3 -B -m experiments.locality.trial_clock transfer > transfer.json
python3 -B -m experiments.locality.trial_replay --extension > extension.json
python3 -B -m experiments.locality.trial_replay > original-development.json
python3 -B -m experiments.locality.trial_replay --transfer > original-transfer.json
```

The extension and original transfer files include seven
`alternative_rounds`. To rotate the corrected transfer references,
call `trial_replay.summary(panels, "plus", hold=i)` on the panels from
`trial_clock.score("transfer")` for `i` from 0 through 7. Check both
paths with `python3 -B -m unittest experiments.locality.test_trial_replay experiments.locality.test_trial_clock`.
