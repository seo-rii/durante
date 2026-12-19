# Runtime backport and measurement identities

[Durante #199](https://github.com/seo-rii/durante/pull/199) changes the
DynamoRIO runtime used for signals, descriptor handling, sparse ELF
loading and JIT code. It retains the work counters and replay ABI.
[Aonohako #342](https://github.com/seo-rii/aonohako/pull/342) packages
the change as the optional `v14r1` worker. These builds have distinct
uses in the experiments.

| Use | Client | Runtime | Evidence |
| --- | --- | --- | --- |
| Original worker reports | Aonohako `durante_v15`, stamped Durante `5d64073` | Original v14 replay patch | Existing v15 installation checks |
| [Installed Dispatch](V15R1.md) | Aonohako `durante_v15r1`, stamped Durante `cd71462` | New replay patch | Separate server, client and core checks |
| New worker package | Aonohako `durante_v14r1`, stamped Durante `9cdb2c3` | New replay patch | v14r1 identity and work-clock checks |
| Historical and held-out direct measurements | Original bare clients | Original registered release core | Pinned panel and binary hashes |
| Local run with the backport | Rebuilt bare Dispatch | Registered backported release core | Diagnostic output only |

The v14r1 source overlay starts at v14. The v15 overlay also starts at
v14 and skips v14r1. A v15 work report still needs its original source
and runtime hashes. Do not apply a v15 installation identity to a v14r1
receipt. The default Aonohako build still selects v7.

## Local diagnostic pair

Use [the same command](TRIAL_RUN.md) with the rebuilt bare client and
`bin64/drrun` under the prepared backported runtime. Keep
`.durante-runtime.json` at the runtime root. No clock flag is needed.
The output's `sha256.core` and `candidate` identify the measured
binaries. The immutable price file describes the calibration run.

| Artifact | Registered SHA-256 |
| --- | --- |
| drrun, both builds | `0d059cb874edc7cfea3036c65dc975c1b0504464182980036a062df7d9bc206b` |
| Backported release core | `ce086de134cab6a52a80bceb1271eee53f602f61d64b5671112a84a1790e56dc` |
| SDK build manifest | `77af79e83a4ffc22f5d44901f23dac7a95baae2d5f492a7ecfcaa29a911dd0c3` |
| Rebuilt bare Dispatch | `d7fbf65bfae295f2a969db7454c08901411da5b8564b4c1a5dcb751dfaf50b69` |
| Replay patch | `f4a67909125264d21545b0c47bd0bd02c393b54e2e0b46b104630ad65b25918b` |

These hashes identify one tested build. A fresh build may embed a
different temporary source path. The launcher rejects unknown binaries
even if the patch matches. The original Dispatch binary was linked
against stock SDK headers and import libraries. Linking the same source
against the prepared SDK changed the GNU build ID and the symbol type
for four private runtime functions in each of the two ELF symbol tables.
The executable code and relocation entries were identical. Keep the
two pairs separate when reproducing results.

## Matched executions

One pass of all 96 [static dispatch controls](DISPATCHES.md) on each
pair reproduced the exact expected instruction counts and stdout.
All measured counters and both predicted times were equal across
builds for all 96. In a separate run of the C++ and Rust histogram
programs on six inputs each, the outputs matched but the instruction
and activity counts differed. The median ratio of the larger to the
smaller worker estimate was 1.0012 and the worst was 1.0316. All 12
decisions at 8 ms agreed. These single runs do not isolate the effect
of the patch from run-to-run variation in the guest.

The [new programs](UNSEEN.md) add 288 ordinary CLI executions on CPU 5.
We ran each of the 72 cases twice per build. For each executable we
alternated which build ran its six cases first, then reversed that
order on the second pass. All stdout hashes matched the worker request
manifest. Aonohako's Go calculator reproduced all 288 predictions.

| Compared | Identical counters | Median time factor | Worst | Same rounded millisecond | Same decisions on the full 2–256 ms grid |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original vs backport | 63/144 | 1.00024 | 1.02604 | 143/144 | 144/144 |
| Original repeats | 33/72 | 1.00024 | 1.01830 | 71/72 | 72/72 |
| Backport repeats | 30/72 | 1.00042 | 1.02125 | 72/72 | 72/72 |

These factors compare worker projections. At an off-grid **6 ms**
deadline, Rust selection on 524,288 distinct keys took 6,005,419 and
5,993,568 projected ns on the original build. The backport predicted
6,061,155 and 6,002,946 ns. Identical decisions on the grid can
therefore coexist with a changed decision at another integer limit.

The two workers passed the embedded and forwarded HTTP work-clock
tests with and without the latency bound. Replaying 1,775 v15 reports
through Go and Python at six limit settings also gave identical JSON
values. With the packages swapped, both workers refused to measure
because the runtime patch did not match their build profile. The
Rust, Python and Go v15 collectors also agreed on the same 512 raw
records, accepting 75 and rejecting 437. Keep these compatibility
checks separate from native accuracy.

For the 6,640 [installed v15 reports](INSTALLED.md), the PR worker's
reference command and Python emitted identical JSONL bytes under
14 settings. These were no deadline, each power of two from 1 through
2,048 ms and the largest unsigned 64-bit millisecond value. The
comparison covers all 92,960 output lines, including field order.

Both PR worker builds also returned the expected answers on the
72 [new cases](UNSEEN.md) through the embedded HTTP server on CPU 3.
For each v15 report we checked one millisecond below, at and above
the rounded-up prediction for both clocks. The 25 distinct limits
applied to all reports, plus the run without a limit, gave 1,872
byte-identical lines across Go and Python. A separate integer
calculation agreed on the decisions. All 72 v14r1 reports were
rejected by the v15 simulator individually and when interleaved
with valid v15 lines. A bare report has no verified stdout and
therefore carries no simulated verdict.

### Rechecking large errors

We selected the five largest held-out installed errors from the
[historical comparison](PROJECTION.md). Two occurred on the same
input. For the four inputs we rebuilt and verified all 16 registered
executables, including the other method and the other compiler.
The new server and the backported diagnostic pair ran on CPUs 5
and 7. Each input on each CPU had four native worker runs, two
ordinary installed reports and two direct Dispatch measurements.
The worker alternated the order of the two methods and reversed it
between CPUs. All 192 worker responses had distinct stream hashes.
The Go counter check reproduced all 64 direct estimates.

The native columns below use the median of four measurements.
Predictions use the first report on each CPU and the **final**
worker clock. All times are milliseconds. Values separated by a
slash give CPU 5 followed by CPU 7.

| Selected case | Native | Installed v15 | Backported Dispatch |
| --- | ---: | ---: | ---: |
| readcalls, GCC byte, 131,089 | 119.59 / 115.09 | 2.38 / 2.38 | 84.70 / 84.70 |
| readcalls, Clang byte, 131,089 | 117.90 / 118.03 | 2.36 / 2.36 | 84.68 / 84.68 |
| writecalls, GCC byte, 49,152 | 68.29 / 67.68 | 2.05 / 2.05 | 49.19 / 49.19 |
| visitset, GCC word, 65,536 of 16,777,216 | 65.80 / 67.85 | 2.12 / 2.12 | 45.93 / 45.93 |
| pursuit, Rust serial, 2,097,152 shuffled | 716.57 / 813.86 | 22.14 / 22.15 | 497.02 / 497.02 |

The GCC buffered reader took 2.48 and 2.42 ms. The installed clock
predicted 2.19 ms and Dispatch predicted 2.18 ms on both CPUs. The
installed clock therefore predicted similar costs for the byte and
buffered readers. All eight method pairs had a native gap of at least
1.25× on both CPUs. Installed v15 got six orders right and Dispatch
got eight. Only four of 16 installed times and five of 16 Dispatch
times were within 1.30× on both CPUs. The worst factors were 50.18×
and 2.26× respectively. These deliberately selected cases test
failure modes. They do not estimate typical accuracy. The executions
also differ in launch environment and client, so this comparison
cannot measure the effect of the runtime patch alone.

## Native and metered runs on the same PR worker

We also built the **v15** server from the Aonohako tree with #342.
Its SHA-256 is
`777ea1791016f0b04d6587e9e3cf114f2353fa9ad677b3cd2f4d8b64969d48be`.
The installed client is still `646c37af`. The server has its own
[registration](trial_package.py) so these results cannot replace
the original [three-problem experiment](UNSEEN.md).

Use the same 12 executables, 18 inputs, expected output hashes and
2–256 ms grid. For each executable and input, collect three native
decisions per deadline on each CPU. The four later decisions must
agree to supply a label. Keep the first native decision on each CPU
for comparison. At 256 ms require six finishes to score time, then
average the two later readings separately on each CPU.

On the same server, collect two ordinary reports per program and
input on each CPU. Reverse the order within each method pair between
CPUs and again on the second pass. Use the first report for all
predictions and the second for repeatability. Reuse the original
bare v15 and Dispatch measurements with **these new native targets**
for comparison. Each prediction uses the same final
[worker clock](PROJECTION.md). No targets from these three problems
enter the fit.

### Results on the 72 cases

The new worker returned **3,456 native decisions and 288 installed
reports**. All 72 cases finished six times at 256 ms. Of the 576
case/limit combinations, the later votes agreed on 436 finishes
and 125 timeouts. The other 15 had mixed votes.

The factor below is the larger time divided by the smaller, using
the worse factor across CPUs. For an order to count, the prediction
on each CPU must select the faster method. The later native runs
agreed on a winner for 31 pairs. In 14 of those, that winner had a
gap of at least 1.25× on each CPU.

| Reading | Times within 1.30× of 72 | Median | Worst | Ratios within 1.30× of 36 | Order of 31 | Clear order of 14 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First native run | 61 | 1.087 | 1.799 | 31 | 25 | 13 |
| Installed v15, Milan | 4 | 1.605 | 2.671 | 30 | 27 | 13 |
| Installed v15, worker projection | 57 | 1.157 | 1.906 | 30 | 27 | 13 |
| Bare v15, worker projection | 57 | 1.157 | 1.919 | 31 | 27 | 13 |
| Dispatch, worker projection | 57 | 1.155 | 1.832 | 31 | 26 | 13 |

The projection improved the installed client's absolute times
without improving its method orders here. It still chose blocks
over the deque in the [rising-window example](UNSEEN.md#a-wrong-choice-on-a-rising-window).
Its largest individual error was on the GCC bucket implementation of
`routecost/16384/global` on CPU 0. It predicted 3.205 ms against
6.109 ms on the worker.

| Reading | CPU | Missed timeout | False timeout | Correct of 561 | Sole finisher of 14 | Submissions of 95 | Exact split sets of 4 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First native run | 0 | 2 | 3 | 556 | 14 | 94 | 4 |
| First native run | 2 | 6 | 1 | 554 | 12 | 95 | 4 |
| Installed v15, Milan | Both | 44 | 0 | 517 | 3 | 84 | 0 |
| Installed v15, worker projection | Both | 10 | 4 | 547 | 8 | 89 | 2 |
| Bare v15, worker projection | Both | 10 | 4 | 547 | 8 | 89 | 2 |
| Dispatch, worker projection | Both | 10 | 4 | 547 | 7 | 88 | 2 |

The two CPUs produced the same counts in the rows marked Both.
Thirteen of the 14 errors were common to installed v15 and Dispatch.
At each input's closest settled timeout and finish, the installed
projection got both ends right in 54 of 64 cases. The first native
readings got 61 and 58 right. In the [whole-submission comparison](PROJECTION.md#near-a-timeout-and-over-a-whole-submission),
23 of 24 problem/limit combinations had settled results for all
four programs. Four had a mix of passes and timeouts. Both clients
identified exactly which programs passed in two of those four.

The 288 installed measurements took 20.710 CPU seconds. The matching
later native measurements at 256 ms used 2.058 CPU seconds, a cost
factor of **10.06×** on these inputs. For 66 of the 72 cases, the
four projections differed by at most 1%. The Go and Python commands
agreed byte for byte on 8,928 JSONL lines at 31 settings, covering
both clocks' rounded deadlines and the neighboring milliseconds.

### Why the deadline error count changed

The original worker and the PR worker gave **the same outcome on
all 548 combinations settled in both runs**. They agreed on 431
finishes and 117 timeouts. Ten original labels became mixed, 13
mixed labels became settled and five remained mixed. All 7,200
response streams across the two native schedules and the 288
installed reports had distinct hashes.

Reusing the very same Dispatch predictions gives five errors on
the shared 548. One additional error on the original-only labels
gave 6 of 558 before. Nine on the newly settled labels gave 14 of
561 here. The change in the set of scored deadlines explains the
difference. It does not establish a regression caused by #342.
Both local sets are too small to qualify the simulation for grading.

### Reproduce the same-server comparison

Run from Durante. The first command checks all four archives before
writing any reports. The viewer uses the new server for the three
new problems and the original installed worker for the 55 historical
problems. The Dispatch viewer uses the earlier worker votes for the
three new problems. Use `package-comparison.json` below to compare
clients against identical votes. Its `dispatch_deadline_overlap` field
also compares the same predictions with the original server's votes.
For each server, `shared` counts labels settled in both runs and
`exclusive` counts labels settled only in that run.

```sh
python3 -B -m experiments.locality.trial_package --reports > reports.jsonl
python3 -B -m experiments.locality.trial_package > package-comparison.json
python3 -B -m experiments.locality.trial_view --installed installed.html
python3 -B -m unittest experiments.locality.test_trial_package
```

For a fresh capture, set `WORKER` to the Aonohako source with #342,
`INSTALL` to the original v15 installation, `IMAGE` to the registered
local image digest and `OUT` to an empty directory outside the tree.
The script builds the server with Go 1.26.11 and the `durante_v15`
tag, then runs it in a network-disabled container pinned to one CPU.
Use the registered host, kernel and toolchains. New captures get
their own fingerprints and do not overwrite the registered results.

```sh
python3 -B -m experiments.locality.trial_limits --unseen --prepare "$OUT/unseen.jsonl.gz"
python3 -B -m experiments.locality.trial_package --prepare "$OUT/schedules"
for cpu in 0 2; do
  taskset -c "$cpu" bash experiments/locality/capture_long.sh \
    "$WORKER" "$INSTALL" "$IMAGE" "$cpu" "$OUT/native-$cpu" \
    --package-native "$OUT/unseen.jsonl.gz"
  taskset -c "$cpu" bash experiments/locality/capture_long.sh \
    "$WORKER" "$INSTALL" "$IMAGE" "$cpu" "$OUT/metered-$cpu" \
    --package-metered "$OUT/schedules/cpu$cpu.jsonl.gz"
done
```

## Check the package

In Aonohako, assemble each source in its own new directory. Run the
build commands from the Aonohako root with `SDK` set to a dedicated
copy of the stock 11.3.0-1 SDK, `ARCHIVE` set to the pinned DynamoRIO
source archive and `OUT` set to an empty directory outside the checkout.
The SDK preparation step updates that copy.

```sh
python3 -B scripts/verify_durante_vendor.py --version v14r1 --output "$OUT/vendor"
python3 -B "$OUT/vendor/toolkit/build_runtime.py" --sdk "$SDK" \
  --work-dir "$OUT/work" --source-archive "$ARCHIVE"
sh scripts/build_durante_client.sh "$OUT/vendor" "$SDK" "$OUT/client"
sh scripts/install_durante_runtime.sh "$SDK" "$OUT/client/libdurante.so" \
  "$OUT/vendor" "$OUT/install"
CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags durante_v14r1 -o "$OUT/server" ./cmd/server
CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags durante_v14r1 -o "$OUT/reference" ./cmd/durante-reference
```

This produces a stamped v14r1 worker package. Use the Aonohako
`verify_durante_work_clock.py` integration test with this package in
the network-disabled validation container. Repeat with
`--no-latency-bound` to check both clock configurations. The test
uses synthetic prices to check routing. It cannot establish the accuracy
of the worker projection.
