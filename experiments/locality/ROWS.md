# Following a row number through a register copy

On the [prefix problem](PREFIXES.md), the Rust trie can load the
next row into a temporary register and copy it back to the index at
the next iteration. The [installed v15r1 measurements](V15R1.md#rechecking-the-five-largest-remaining-errors)
charged almost no load delay. They even made wide keys look cheaper
than narrow keys. Both inputs take the same number of trie steps.

The [candidate sampler](https://github.com/seo-rii/durante/blob/aaa5453286af754b92caf6715426068eb2ef82e1/client/README.md#L456)
recognizes a tested 32-bit result, a backward edge to a full register
copy and a return to the same load. It checks the table base and
the entire index, including after an optional bounds check. An
insertion, restart or new sample breaks the chain. A match uses the
existing fixed-row charge and cap. The client reads no guest table
entries. Every program uses the same sampler, prices and clock.

**Keep native grading enabled.** The candidate corrects the direction
of the Rust trie's change in cost and reduces the worst error on the
historical folds from 9.04× to 5.91×. It still misses the 64 ms
timeout. No deadline correction held over all four readings from each
client. The candidate has no registered Aonohako installation.

## Controls

The [assembly tests](https://github.com/seo-rii/durante/blob/aaa5453286af754b92caf6715426068eb2ef82e1/tests/locality_client.py#L1807)
compare the same read with and without a copy. They run with ordinary
reporting and with the live work page.

| Path | Expected `activity.load_delay_x4` |
| --- | ---: |
| Direct, copied, copied without a bounds check, exit to outer loop | 512 |
| Nearby rows, missing or reversed copy, partial register, changed table base, insertion | 0 |

[Replay tests](https://github.com/seo-rii/durante/blob/aaa5453286af754b92caf6715426068eb2ef82e1/tests/test_client_replay.py)
also exercise the instruction decoder and the state carried between
sampled blocks.

A [longer control](copied_rows.S) fills the same 2²² rows of eight
bytes in every build. It then follows 2²² links using a full-period
linear congruential generator modulo 2¹², 2¹⁹ or 2²². The two
columns give the same next row. Both versions execute a MOV at
the loop latch. The direct form moves the index into itself. The
other copies the load result from a separate register. Each binary
checks the final index and executes exactly 96,469,005 instructions.
The [schedule](copied_rows.py) keeps these six builds separate from
the problem scores.

The control client assigned zero load delay to all three copied
loops. The new sampler recovered the exact direct-loop delay on
both passes on each CPU. Other counters for each binary stayed
the same. The two forms can still have different register pressure.
For the copied form, the table uses the public worker clock for the
estimates and the median of eight uninstrumented launches per CPU
for the native columns. Times are in milliseconds.

| Active rows | Recovered `load_delay_x4` | Control | Copy check | Native CPU 0 / 2 |
| --- | ---: | ---: | ---: | ---: |
| 4,096 | 64,960 | 17.798 | 22.332 | 24.560 / 22.389 |
| 524,288 | 704,704 | 17.798 | 66.981 | 134.954 / 220.317 |
| 4,194,304 | 1,770,592 | 17.798 | 141.372 | 560.584 / 577.956 |

The direct form stayed at 18.018, 62.667 and 137.058 ms with
both clients. Even with a verified dependency the largest working
set is about four times slower than either estimate on this host.

## Comparing the same programs

The [direct capture](trial_rows.py) pairs a GCC 12.2 build of the
[Dispatch control](https://github.com/seo-rii/durante/tree/cd71462ab02c2a8e50475dce5c98bd3a624fe526/client)
(`base`) with the same build including the copy check (`plus`). Both
use the [original direct runtime](model.json) without a worker source
note. The installed v15r1 server has a different runtime and client
identity. Compare only the two direct clients within this experiment.

* 61 problems, 473 inputs and four builds per input give 1,892 cases.
  Each case on each CPU has eight native launches shared by both
  clients and two runs of each client. That gives 30,272 native and
  15,136 metered launches.
* CPU 0 and CPU 2 retain each problem's registered order. The meter
  uses `-rep_bytes` and the `-live_work_v1` page. Every launch uses
  the same [isolated 60-second timer](DISPATCH.md#matched-comparison).
  The capture checks ASLR, the model and build digests, stdin, stdout,
  CPU accounting and agreement of the terminal and live counters.
* All 1,892 cases contribute to measurement cost and counter spread.
  [The worker's UTF-8 input contract](TRIAL_LIMITS.md) excludes 48
  `ranking`, 16 `islands` and all 48 `range_min` cases. This leaves
  1,780 cases on 60 problems with native worker votes.
* Use the first reading per client and CPU. Compare both to the same
  [native targets](V15R1.md#what-the-comparison-measures) at each
  deadline. The eight direct native launches only measure cost.
  The 55 historical problems use both the 24 omitted-batch clocks
  and the single public clock. The two [density problems](PAGE_POLICY.md)
  and three [later problems](UNSEEN.md) use only the public clock.
  The latter use native votes from the v15r1 server. All clock fits
  come from the original Writeback history. The sampler was developed
  after observing the prefix error.

## Rust trie

First predictions from the public worker clock in milliseconds.
The native columns use the two later worker CPU readings at the
largest registered deadline. These are means for each CPU.

| 262,144 keys | Native CPU 0 / 2 | Control CPU 0 / 2 | Copy check CPU 0 / 2 |
| --- | ---: | ---: | ---: |
| 12-bit | 30.059 / 30.289 | 23.198 / 23.217 | 24.622 / 24.604 |
| 32-bit | 186.084 / 75.754 | 20.675 / 20.676 | 31.092 / 31.083 |

Across all four reports on the wide keys, `load_delay_x4` rose from
126–169 to 149,382–149,425. The two CPUs now agree that widening
the keys costs more, but the estimates still fall below 32 ms.
The GCC trie on the same wide input stayed at 49.786 ms in all
eight reports.

Across all 1,892 cases compare the minimum and maximum load delay of
the four readings from each client. Touching ranges count as overlap.
The ranges overlapped on 1,885 cases. All four new readings exceeded
all four control readings for every one of the six Rust trie inputs
and for `bundles/rust-heap/192000/tied/shuffled`. The latter moved
from 270 to 313, both seen on CPU 0 with a single client in the
[earlier Dispatch study](DISPATCH.md). A gap alone cannot establish
that the matcher caused the difference.

## Do the decisions change?

Across the 55 historical problems the worst timing error fell,
but the set of passing builds was no more accurate. A case counts
as within 1.30× only if the first estimate meets the bound on
both CPUs. For the error factors take the worse CPU for each case.
Each CPU has 12,894 decisions where the four later native votes agree.

| Clock | Client | Times within 1.30× out of 1,660 | Median error | Worst error | Missed timeouts on CPU 0 / 2 | False timeouts on CPU 0 / 2 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Omitted batch | Control | 1,071 | 1.217× | 9.037× | 87 / 87 | 129 / 128 |
| Omitted batch | Copy check | 1,072 | 1.218× | 5.912× | 87 / 87 | 128 / 128 |
| Public | Control | 1,101 | 1.205× | 9.000× | 81 / 81 | 118 / 118 |
| Public | Copy check | 1,103 | 1.205× | 5.985× | 80 / 80 | 118 / 118 |

With the omitted-batch clocks both clients reproduced 440 of 446
clear method orders and 51 of 71 exact passing sets. With the public
clock each reproduced 441 orders and 52 passing sets. On the two
density problems both had 36 of 48 times within 1.30× and nine
errors per CPU in 372 settled decisions. On the three later problems
both had 65 of 72 times within 1.30× and 12 errors per CPU in 562.

The only changed first decisions were at 4 ms on [cargo bookings](CARGOES.md).
With the public clock, the Rust sweep on 16,384 ordered short
intervals went from 3.996 / 3.997 to 4.003 / 4.003 ms. All four
later native votes were timeouts. The first reports all had
`load_delay_x4` of 169. The control predicted a timeout once in
four readings and the candidate three times. The omitted-batch
comparison changed one first decision on CPU 0, also on `cargoes`.

For each settled limit, `repeat_decisions.correct_counts[i][j]`
counts cases where the control got i of four readings right and the
candidate got j right. Across every comparison, **zero** decisions
went from four wrong to four correct, or the reverse. Treating a
single reading near the cutoff as evidence of improvement would
overstate the result.

## Cost across all 61 problems

Total child CPU time for the two passes per CPU rose from 850.515
to 854.752 seconds, a 0.50% increase. Relative to the sum of the
eight-run native medians for the same cases and CPUs, one pass cost
5.55× and 5.57× respectively, averaged over both passes. These
figures include startup and instrumentation. They exclude the cost
of compiling the programs and preparing the inputs.

For each case and CPU, divide the total of both new meter runs by
the total of both control runs. This gives short and long cases
equal weight. The tails use nearest ranks.

| CPU | 5th percentile | Median | 95th percentile | Lower CPU cost out of 1,892 |
| --- | ---: | ---: | ---: | ---: |
| 0 | 0.908 | 1.000 | 1.177 | 949 |
| 2 | 0.889 | 0.998 | 1.172 | 976 |

## Cost on the v15r1 runtime

As a separate check, CPUs 1 and 3 ran 112 registered C++ and Rust
cases from the routes, arrays and lineage batches on the v15r1
runtime. Both clients were still bare GCC 12.2 builds. We ran each
pair in both orders, with and without the live page. This gave
896 paired comparisons. The 112 cases are a subset of the programs
above. The runtime and CPU order differ. We report the costs separately.

| Total child CPU seconds | Control | Copy check | Ratio |
| --- | ---: | ---: | ---: |
| Ordinary reporting | 57.734 | 57.793 | 1.001 |
| With the live page | 58.266 | 57.683 | 0.990 |
| Both | 116.000 | 115.476 | 0.995 |

For each case, CPU and mode take the geometric mean of the two
ratios with opposite orders. Take the median within each executable,
then across the 20 executables. Ten had lower CPU cost. The median
ratio was 1.001. Resampling the executables 4,000 times with seed
20261220 gave a central 95% interval of 0.990 to 1.004. These data
do not establish a speedup.

For each client, 106 of 112 cases had all eight worker estimates
within 1% of each other. The largest ratio was 1.014 for the control
and 1.018 with the copy check. The Go reference test reproduced both
clock values and the adjacent positive deadline decisions on all
1,792 measurements in this check.

## Replay

Run from the Durante experiments checkout with Python 3.11 or later
and NumPy. The archived comparison requires no live worker.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.copied_rows > controls.json
python3 -B -m experiments.locality.trial_rows > comparison.json
python3 -B -m experiments.locality.trial_view --rows rows.html
python3 -B -m experiments.locality.trial_counters rows > rows.jsonl
```

Open `rows.html` locally. It starts with the prefix problem and
uses the public clock for both clients. The four suites cover all
1,780 cases with worker votes. Select a different core to compare
first readings and inspect the deadlines for the selected case.
For a numerical replay, `history.cross_validation` uses the 24
omitted-batch clocks and `history.frozen` matches the viewer.

To verify both clocks against Aonohako, set `COUNTERS` to the
absolute path of `rows.jsonl`. Run from the Aonohako checkout.

```sh
AONOHAKO_TEST_DURANTE_COUNTERS="$COUNTERS" go test -count=1 -v -tags durante_v15r1 \
  ./internal/durante/reference -run '^TestV15Counter'
```

The [counter export](trial_counters.py) includes 15,136 problem
measurements and 48 control measurements. It contains no native
timing or installation receipt. The Go test checks both estimates in
nanoseconds, the rounded millisecond values and the simulated decisions
around each positive threshold. Raw counters remain unverified diagnostics.

### Fresh capture

Use the registered compilers, the DynamoRIO 11.3 SDK and the
`drrun` and core digests in [the model](model.json). In each client
checkout, build the client with the same compiler and SDK.

```sh
cmake -S client -B build -DCMAKE_BUILD_TYPE=Release -DDynamoRIO_DIR="$SDK/cmake"
cmake --build build --target durante
```

Copy `build/libdurante.so` from each build to `base.so` and `plus.so`
in the same directory. The resolved paths must have equal lengths.
Use the client digests in [the capture script](trial_rows.py).

Set `DRRUN` to the registered direct launcher, `CLIENTS` to the
directory with both libraries and `OUT` to an existing output
directory. Run each CPU with a fresh archive name. On interruption
the same per-CPU directory can supply completed, checked panels.
Keep new measurements separate from the pinned archives.

```sh
python3 -B -m experiments.locality.copied_rows --drrun "$DRRUN" \
  --base "$CLIENTS/base.so" --plus "$CLIENTS/plus.so" --capture "$OUT/controls.json.gz"
for cpu in 0 2; do
  python3 -B -m experiments.locality.trial_rows --cpu "$cpu" \
    --drrun "$DRRUN" --base "$CLIENTS/base.so" --plus "$CLIENTS/plus.so" \
    --directory "$OUT/panels-$cpu" --capture "$OUT/rows-$cpu.json.gz"
done
```
