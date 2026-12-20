# When one table read selects the next

The [period check](CADENCE.md) detected a scan across two regions
but missed the dependency in a compiled state machine. On the largest
Rust row-major automaton, a direct client estimated **17.51 ms** against
**147.35 ms** of native CPU on core 1. Following the index into the
next iteration raised that estimate to **111.91 ms** with the same
prices. Later tests exposed other ways to lose that dependency.
None of these diagnostic builds supplies a worker receipt.
**Keep native verdicts for grading.**

## What the client observes

The six steps below each compare one change with its immediate predecessor.
All use the [same clock](PROJECTION.md) without a problem name, a
language switch or a deadline in the cost calculation.

* [Index walk](https://github.com/seo-rii/durante/commit/3d51ddf3b368f643a607687c4cffe531a43a0731)
  follows a loaded index through a register copy or a separate
  unsigned bounds check. The sampler compares the offsets of the
  selected elements on two completed trips.
* [Record walk](https://github.com/seo-rii/durante/commit/ca0a50d87366751ac6b0e9b59cc03ec02cefec90)
  follows one of two fields in a record. It accepts a register
  copy or a matching four-byte stack spill and reload.
* [Table loop](https://github.com/seo-rii/durante/commit/86ada397d127ccd67e7141e8dfa82cb1e9c5739e)
  allows an in-place update and two arrays sharing a bounded column
  index. It checks the back edge, the table base and the register
  that supplies the next row.
* The [warm row check](https://github.com/seo-rii/durante/commit/c0a4d600fa44dab90a9c0938f1bac73735e23ee8)
  uses the two existing histories of 4 KiB regions. A recent origin
  and a successor in the same region add no delay. A hit only in
  the longer history can cost up to 16 cycles. The tags represent
  offsets from table starts. Two tables can share a tag. These
  tests cannot establish hardware cache residency.
* The [signed link check](https://github.com/seo-rii/durante/commit/24087507b24776a5db0222171ec10a3a3dab83f6)
  follows the chosen four-byte field of an eight-byte tree node
  through a sign test. A negative result denotes a leaf. Both
  the starting row and the next node must fit a nonnegative signed
  32-bit index. The table base must survive the return to the load.
* [Signed loop](https://github.com/seo-rii/durante/commit/634fbb7a2f923044dd4bbf1835f2a34d3e96132f)
  also follows a nonnegative branch back to the load or through
  a self-copy and a bounds check. The code checks the selector
  against zero or one and rejects writes that break the link.

## From assembly to compiled programs

The [matched loops](feedback_walk.S) fill the same 16 MiB allocation,
then read the same sequence of locations. One loop uses the loaded
row for the next address. The other computes the next index
independently. Both paths calculate the same checksum, including
prefix sums of the loaded values and the element indices. Each
executes 26,534,340 instructions. The tests require identical
counters except for load delay within each input across both
clients and repeats.

The original 12 inputs use 4 KiB, 512 KiB and 16 MiB working sets,
two loop forms and both sources for the next address. The
[40 additional inputs](https://github.com/seo-rii/durante/commit/e12c8ddd95ff6922a0e799b442f7dceb23139562)
fill in every other power of two in that range. This is a controlled
size sweep. Some sizes had already been used to inspect the effect
of table initialization.

The [automaton](automaton.py) informed the index walk design. The
[road network](https://github.com/seo-rii/durante/commit/10986adf55f0e45e39405a0df09be4a8a134eb09)
was registered after that client was fixed. Its toll calculation
reads two fields. On the largest Rust input on CPU 1 the index walk
still predicted 9.456 ms against 142.097 ms in the record walk
experiment. Following the fields raised the estimate to 101.702 ms.

We then registered a [weighted state machine](https://github.com/seo-rii/durante/commit/245187d212dd9b41d158f6c64dde725ade16208b)
after fixing the record walk. Both C++ and Rust store the next state
and score either together or in separate arrays. On each symbol
the solver reads a column and updates the row. The old rule missed
both layouts. On the largest global Rust input on CPU 1, the table
loop raised the estimate from 14.54 to 87.03 ms for records and
from 16.14 to 63.93 ms for separate arrays. Native medians were
119.80 and 112.19 ms. These cases informed the next design.

## What changed on the development inputs

On each of CPUs 1 and 2, four native runs precede the four measured
runs and four follow them. Use the median of all eight native times
on that CPU and the first reading per client. For each input retain
the larger error factor across CPUs. The factor is the larger time
divided by the smaller. Each experiment has its own native timings
on a shared host. Compare the two sides of a row together.

| Change | Inputs | Median factor | Worst factor | Within 1.30× |
| --- | --- | ---: | ---: | ---: |
| Index walk | Automaton | 1.532 → 1.221 | 8.414 → 2.128 | 6 → 15 of 24 |
| Record walk | Roads | 1.576 → 1.363 | 15.027 → 1.960 | 5 → 4 of 12 |
| Table loop | Weighted machine | 1.382 → 1.519 | 8.238 → 2.572 | 6 → 3 of 24 |
| Warm rows | Weighted machine | 1.545 → 1.325 | 2.561 → 1.889 | 6 → 10 of 24 |
| Warm rows | Automaton | 1.230 → 1.241 | 2.464 → 2.675 | 16 → 13 of 24 |
| Warm rows | Size sweep | 1.313 → 1.313 | 3.383 → 2.693 | 20 → 20 of 40 |
| Signed links | Prefix decoder | 1.189 → 1.178 | 3.841 → 3.826 | 17 → 18 of 24 |
| Signed links | Decision trees | 1.243 → 1.246 | 4.563 → 4.533 | 13 → 13 of 24 |
| Signed loop | Decision trees | 1.262 → 1.254 | 3.844 → 2.334 | 14 → 14 of 24 |

Large underestimates can shrink while more cases leave the 1.30×
band. This happened for both the road network and the weighted
machine. Adding a charge for the longest jumps can also overprice
the short working sets. The two row histories improved the weighted
machine while the automaton lost three cases inside the band.

### Two different ways to follow a tree

We [registered a prefix decoder](https://github.com/seo-rii/durante/commit/4e3bcd066fc431fb85cd95accc2070401f6a408e)
after fixing the warm row client. For global queries on the 19-bit
Rust tree, CPU 1 and CPU 2 measured 139.63 and 129.43 ms. The
client estimated 15.14 and 15.13 ms. A [separate repeat](trial_row_total.py)
on CPUs 5 and 6 gave 48.99 and 55.58 ms against 22.24 and 23.06 ms
on local queries. These CPUs share physical cores with 1 and 2.
The estimates stayed near 15.14 ms for both input distributions.
Keep those 576 launches separate.

Following the signed link raised the global estimate from about
15.14 to 28.66 ms on CPUs 1 and 2. Native medians during that
comparison were 50.81 and 58.20 ms. For local queries the estimate
rose to 23.00 ms and the medians were 21.72 and 23.60 ms.

We then [registered two decision tree layouts](https://github.com/seo-rii/durante/commit/c37f4be6c7ebaabdbfd32222b998cbab220b0692).
On the breadth-first Rust tree of depth 19, global queries cost
45.88 and 30.13 ms against 11.93 and 11.98 ms locally. Both clients
predicted about 10 ms in all four cases. Here the nonnegative
branch returns to the read. Tracking that branch brought 18 of
24 CPU-specific slowdown ratios within 1.30×, up from 16. These
trees had informed the change by then. The subsequent
[nearest XOR test](XORNEAREST.md) stayed separate throughout.

## Comparing the first and last clients directly

We [ran both endpoints together](trial_final_rows.py) on the
[same runtime](PR_RUNTIME.md). The two client SHA-256 prefixes
were `6539d71f` and `28f54edc`. This comparison uses new runs for
every input. The first client predates the [row copy](ROWS.md).
No number below adds up the incremental changes.

| Local reference | Cases | Within 1.30× | Worst factor |
| --- | ---: | ---: | ---: |
| Assembly controls | 46 | 10 → 31 | 32.233 → 2.261 |
| Matched loops | 12 | 6 → 8 | 15.723 → 2.486 |
| Size sweep | 40 | 21 → 22 | 16.986 → 3.142 |
| Automaton | 24 | 2 → 3 | 11.974 → 2.174 |
| Roads | 12 | 1 → 2 | 24.483 → 3.191 |
| Weighted machine | 24 | 6 → 10 | 7.101 → 1.864 |
| Prefix decoder | 24 | 17 → 19 | 4.927 → 2.981 |
| Decision trees | 24 | 14 → 13 | 4.075 → 2.375 |
| All additional cases | 206 | 77 → 108 | 32.233 → 3.191 |

The median factor fell from 1.479 to 1.270 and the 95th percentile
from 8.003 to 2.261. Assembly accounted for 24 of the 31 net gains
inside the band. On compiled programs the count rose from 40 to 47
of 108. Both clients changed their predicted nanoseconds between
repeats on 111 of the 412 CPU and input combinations.

These 4,944 launches cost 106.974 and 108.650 CPU seconds for the
two clients, a 1.57% increase. The native runs used 237.948 seconds
for four times as many executions as either client. Per execution
the measured costs were 1.798× and 1.826× native. These workloads
include tight assembly loops. They do not represent the mix of
submissions on a judge.

## Deadline decisions across 64 registered problems

The [entry protocol](ENTRY.md#experiment) covers 256 executables,
491 inputs and 1,964 executable and input combinations. On CPU 0
and CPU 3, each combination ran twice per client in opposite orders.
That gives 15,712 metered launches per comparison. Total CPU time
in the table includes every launch, including the 160 combinations
without a matching worker request.

For the other 1,804 combinations from 61 problems, the executable,
input and expected output match existing worker requests. Use the
[first prediction on each diagnostic CPU](trial_origins.py)
against the same mean of the four later native readings on worker
CPUs 0 and 2. Keep the larger error per combination. The largest
registered deadline was 256 ms for 1,116 combinations and 2,048 ms
for 688. Each problem had eight limits. At each limit, hold out
the first native reading on each worker CPU. The next four votes
agreed 14,014 times and split 418 times.

The first two result columns use the first prediction per CPU.
A stable correction requires four wrong predictions before the
change and four correct ones after it. A stable regression requires
the reverse. For example, in the direct comparison with warm rows,
both CPUs gained three correct first predictions but only two
corrections held across all four predictions.

| Comparison | Within 1.30× of 1,804 | Correct of 14,014 on CPU 0 / CPU 3 | Stable fixes / regressions | CPU seconds | Change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Index walk | 1,377 → 1,378 | 13,795 / 13,795 → 13,796 / 13,796 | 0 / 0 | 851.248 → 850.678 | -0.067% |
| Record walk | 1,378 → 1,377 | 13,794 / 13,796 → 13,795 / 13,796 | 0 / 0 | 843.666 → 849.015 | +0.634% |
| Table loop | 1,377 → 1,379 | 13,796 / 13,795 → 13,794 / 13,796 | 0 / 0 | 841.010 → 837.075 | -0.468% |
| Warm rows | 1,378 → 1,378 | 13,795 / 13,795 → 13,796 / 13,795 | 0 / 0 | 845.802 → 844.505 | -0.153% |
| Signed links | 1,378 → 1,377 | 13,795 / 13,795 → 13,795 / 13,796 | 0 / 0 | 853.286 → 858.108 | +0.565% |
| Signed loop | 1,377 → 1,380 | 13,795 / 13,795 → 13,795 / 13,795 | 0 / 0 | 853.958 → 854.326 | +0.043% |
| Original → warm rows | 1,376 → 1,378 | 13,793 / 13,793 → 13,796 / 13,796 | 2 / 0 | 827.538 → 831.359 | +0.462% |
| Original → signed loop | 1,376 → 1,379 | 13,794 / 13,794 → 13,796 / 13,796 | 2 / 0 | 838.976 → 847.972 | +1.072% |

On the final comparison the median factor rounded to 1.144 and
the 95th percentile to 1.685 on both sides. The largest error
fell from 6.337 to 3.205. The number inside 1.30× rose by three
while the number inside 1.10× fell from 690 to 685. Only two
settled first decisions changed on each CPU. Both improved.

The run on CPU 0 stopped after 1,399 groups because DynamoRIO
could not register the client for the next group. We checked the
input and binary hashes, kept all complete groups unchanged and
restarted that group from the first of its four runs. Each group
appears once. The totals cover only the completed groups.

## Checking the same limits through the installed worker

[The three-client replay](trial_candidate.py) adds the installed
v15r1 client without changing the prices or running a new fit.
It matches request hashes to 7,312 installed measurements and
uses 87,744 native launches. For each combination there are
eight limits, two worker CPUs and three native runs per CPU and
limit. Only the last two native runs on each CPU supply the
reference. The first native runs show how often a fresh native
execution matched that reference.

The installed client ran twice on each of CPUs 0 and 2. For the
common schedule, the two direct clients ran twice on CPUs 0 and 3.
For the decision trees, they ran on CPUs 1 and 2. Read each pair
of counts in that order. The original and signed clients ran
together. The installed client used separate worker captures,
so CPU time differences against it include other changes in
the measurement environment.

A prediction exactly at the limit passes. For a whole submission,
take the maximum prediction over its registered inputs with the
same CPU and repeat index. One input with four native timeout
votes settles the submission even when another input has mixed
votes. A pass requires four native passes on every input. Leave
the remaining submission limits out of the score.

### First decisions and errors that repeated

The combined comparison has 14,014 settled input limits and
1,886 settled submission limits. Exclude 418 and 66 respectively.
The decision trees contribute 185 and 29 settled limits with
seven and three exclusions. They use a separate set of worker
requests. These are the same trees as in the local experiment.

The first two numeric columns give correct predictions on each
CPU. The last two count missed timeouts followed by false timeouts
that recurred on **all four runs**. There are only two first
native runs to check against the four reference votes.

| Set | Source | Inputs, correct | Submissions, correct | Inputs, missed / false | Submissions, missed / false |
| --- | --- | ---: | ---: | ---: | ---: |
| Combined | First native | 13,946 / 13,938 | 1,873 / 1,869 | — | — |
| Combined | Installed v15r1 | 13,792 / 13,793 | 1,829 / 1,829 | 94 / 127 | 48 / 9 |
| Combined | Original | 13,794 / 13,794 | 1,829 / 1,829 | 93 / 127 | 48 / 9 |
| Combined | Signed loop | 13,796 / 13,796 | 1,831 / 1,831 | 91 / 127 | 46 / 9 |
| Decision trees | First native | 183 / 180 | 28 / 28 | — | — |
| Decision trees | Installed v15r1 | 178 / 178 | 24 / 24 | 5 / 2 | 5 / 0 |
| Decision trees | Original | 178 / 178 | 24 / 24 | 5 / 2 | 5 / 0 |
| Decision trees | Signed loop | 181 / 181 | 27 / 27 | 2 / 2 | 2 / 0 |

The two corrected input limits also changed the verdict for the
whole submission. Both were timeout misses on 262,144 wide trie
keys, at 64 ms for GCC and 32 ms for Rust. The 64 ms Rust miss
remained. In the two later batches of 72 combinations each, the
original and signed clients had no stable changes.

For each client, 51 of 61 problems had at least one input limit
that the client got wrong four times. At submission level the
count was 33 problems. The signed client had four stable
corrections against the installed client. These included a
buffered read and a batched sensor input alongside the two trie
inputs. The number of four-run errors fell by three. On
`windowmax/gcc-blocks/4096/random`, the installed runs split
three passes to one timeout at 2 ms. Both direct clients gave
2,002,395 ns four times. All six native runs passed.

On the decision trees, the signed client corrected three 16 ms
timeouts on the global inputs of depth 19. These were both GCC
layouts and the breadth-first Rust layout. All three corrections
survived grouping by submission. The test covered one problem
that informed the change.

### Error factors against the worker

The reference time is the mean of the four held-out native CPU
times at the largest limit for each problem. Use the larger error
factor from the first prediction on each CPU.

| Set | Source | Within 1.30× | Median | p95 | Worst | Largest error on |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Combined | Installed v15r1 | 1,371 of 1,804 | 1.145 | 1.685 | 6.595 | `prefixes/rust-trie/262144/wide` |
| Combined | Original | 1,376 of 1,804 | 1.144 | 1.685 | 6.337 | `prefixes/rust-trie/262144/wide` |
| Combined | Signed loop | 1,379 of 1,804 | 1.144 | 1.685 | 3.205 | `records/gcc-direct/32768/ordered` |
| Decision trees | Installed v15r1 | 13 of 24 | 1.253 | 3.160 | 3.939 | `branch-layout/rust-breadth/19/global` |
| Decision trees | Original | 13 of 24 | 1.252 | 3.204 | 3.877 | `branch-layout/rust-breadth/19/global` |
| Decision trees | Signed loop | 17 of 24 | 1.226 | 1.788 | 2.528 | `branch-layout/rust-preorder/19/global` |

The local tree comparison used eight surrounding native readings
per CPU. Against that reference, the count within 1.30× fell from
14 to 13. Against the worker it rose from 13 to 17. Comparing
the same predictions with different references can reverse the
direction of the result.

### CPU cost for the matched requests

Each column counts four runs per combination. For native CPU time
use the four readings that set the timing reference above. For
each client use both measured runs on both CPUs, including the
second prediction even when it differs from the first. Times are
total CPU seconds. Parentheses show the ratio to native CPU time.

| Set | Combinations | Runs per column | Native | Installed v15r1 | Original | Signed loop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| History | 1,660 | 6,640 | 130.212 | 751.909 (5.77×) | 739.718 (5.68×) | 747.337 (5.74×) |
| First unseen set | 72 | 288 | 1.904 | 22.130 (11.62×) | 22.121 (11.62×) | 22.534 (11.83×) |
| Prospective | 72 | 288 | 1.648 | 21.212 (12.87×) | 22.742 (13.80×) | 22.995 (13.95×) |
| Combined | 1,804 | 7,216 | 133.765 | 795.251 (5.95×) | 784.582 (5.87×) | 792.865 (5.93×) |
| Decision trees | 24 | 96 | 1.127 | 8.288 (7.36×) | 8.419 (7.47×) | 8.602 (7.64×) |

The first three rows partition the combined set. The
[prospective set](PROSPECTIVE.md) has a larger overhead ratio
and shorter native runs than the historical set. For the combined requests,
the installed worker used 5.95 times the native CPU time. A faster
report reader cannot recover that measurement cost.

The [separate XOR test](XORNEAREST.md) held the clients and
prices fixed before acquiring any native readings. Of 184 settled
input limits, first native runs reproduced 184 on each CPU, the
installed client 180, and both direct clients 179. On the local
9-bit Rust trie at 4 ms the installed client was right four times,
the original direct client twice and the signed client never.
All three clients got 29 of 30 settled submission limits right.
The improvements above do not establish a reliable replacement
for native judging.

## Replay

Run from the Durante checkout with the test helpers on the Python
path. The commands use the archived inputs and counters. They
require neither a running worker nor a new model fit.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_candidate > comparisons.json
python3 -B -m experiments.locality.trial_view --row-history origin-comparison.html
python3 -B -m experiments.locality.trial_xornearest
python3 -B -m experiments.locality.trial_xor_count
```

For a single comparison run the module below with no arguments
for the report. To check the Go arithmetic, use the second column
as the argument to `python3 -B -m experiments.locality.trial_counters`.
Only metered rows enter the vector stream. Each contains both
the unadjusted estimate and the fixed worker projection.

| Module under `experiments.locality` | Counter argument | Vectors |
| --- | --- | ---: |
| [trial_feedback](trial_feedback.py) | `index-walk` | 16,096 |
| [trial_record_walk](trial_record_walk.py) | `record-walk` | 16,288 |
| [trial_table_loop](trial_table_loop.py) | `table-loop` | 16,288 |
| [trial_warm_rows](trial_warm_rows.py) | `warm-rows` | 16,976 |
| [trial_row_total](trial_row_total.py) | `row-total` | 17,168 |
| [trial_tree_rows](trial_tree_rows.py) | `tree-rows` | 17,360 |
| [trial_loop_rows](trial_loop_rows.py) | `loop-rows` | 17,360 |
| [trial_final_rows](trial_final_rows.py) | `final-rows` | 17,360 |

The argument `feedback` is reserved for the older
[arithmetic experiment](FEEDBACK.md). `row-holdout` and
`row-xor-count` export the two [XOR comparisons](XORNEAREST.md)
separately. Each produces 192 vectors.

For a new capture, specify `--cohort`, `--cpu`, `--drrun`,
`--base`, `--plus` and a new path after `--capture`. The module
checks the client digests and the [runtime](PR_RUNTIME.md).
The archived commands read the pinned captures. A new measurement
stays separate from those results.

For one trusted executable and a set of local inputs, see
[the measurement command](TRIAL_RUN.md). It checks expected
stdout for each input. Its diagnostic estimates have no worker
installation receipt.
