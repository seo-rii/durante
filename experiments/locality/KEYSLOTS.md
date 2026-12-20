# Hold the request sequence fixed and move the counters

## Question and protocol before measurement

The [room key example](CHANGE_PRESSURE.md) underestimated the cost of
updating a list in a large array. Its local and global inputs also
changed the issue rate, branches and number of updates. Here the
request sequence, number of updates, output and size of the allocated
arrays stay fixed within each comparison. Only the mapping from a
logical key to a physical slot changes. Keep the original worker,
default dispatch, price table and conversion. Apply no correction
learned from the new data.

For 1,048,576 requests compute the sum of distances between all pairs
of equal keys. On request i for a key seen c times at positions with
sum s, add ic − s. Increment c and add i to s. The [oracle](keyslots.py)
instead weights the j-th occurrence of a key with frequency f by
2j − (f − 1), counting occurrences from zero. It uses logical keys
only. Even the single-key total (N³ − N) / 6 fits in 64 bits.

Use a table of 524,288 slots and two unsigned 64-bit counters per
slot. The [C++](keyslots.cpp) and [Rust](keyslots.rs) builds either
pack both counters in each record or split them between two arrays.
All four allocate 8 MiB of table space. First touch, initialization
and page faults are part of the observed cost. The test cannot
attribute the whole difference to a particular level of cache.

Use the high 19 bits of xorshift32 with seed `0x3af17d69` and mask
the result by A − 1. For A of 256, 4,096, 32,768, 131,072 and 524,288,
compare multipliers 1 and 2,654,435,761. Multiply the logical key and
mask by 524,287 to get the physical slot. Both multipliers are odd,
so distinct logical keys remain distinct. Send both as ten decimal
digits. The same executable handles both mappings. At full width
the two mappings can reach the same set of slots.

## Comparisons

Keep all 20 spread versus dense pairs. For each of the 40 cases use
native Aonohako on CPUs 0 and 2 at eight limits doubling from 2 to
256 ms. With three runs per limit and CPU that gives 1,920 launches.
Reserve the first run as a baseline. Require the four later votes
to agree for an input verdict. One such timeout is sufficient to fail
a submission. All its inputs must pass unanimously for acceptance.
Use the four later times at 256 ms for the native mean. Keep all 160
installed v15r1 reports and use the first estimate per CPU for timing
comparisons. Check both repetitions for verdicts.

For each pair report the spread to dense time ratio. Count a clear
order if the same layout costs at least 1.25 times as much on both
native CPUs. Check the direction and the 1.25 threshold separately
on both first predictions. Measure changes in instruction counts and
sampled regions. Compare the same builds under the original direct
client and the signed loop client, keeping their local native times
separate from the worker. This is a targeted diagnostic selected
after seeing the LRU failure. Keep it separate from the three-problem
test and the [selected limits](WINDOWS.md).

## Same report, different verdict

The default worker produced the **same complete measurement eight
times** for the two `gcc-split/32768` inputs. All eight reports
contain 33,070,086 instructions and seven region insertions. They
give the same estimate of 5,994,954 ns. At 16 ms the four held-out
native votes passed the dense input and all four timed out on the
spread input.

| Mapping | CPU 0 times at 256 ms | CPU 2 times at 256 ms | Estimated ms | Native verdict at 16 ms |
| --- | --- | --- | ---: | --- |
| Dense | 13.064, 12.598 | 12.890, 12.117 | 5.995 | Pass |
| Spread | 15.141, 16.159 | 17.618, 19.238 | 5.995 | Timeout |

The 256 ms times above come from separate launches. We used the
actual 16 ms votes for the decision. On this host, each native CPU
also ran the spread mapping more slowly in the separate direct
comparison, by factors of 1.50 and 1.74 on CPUs 1 and 3.

Any deterministic function of the report and deadline must return
the same answer on these two inputs. At least one answer will be
wrong on all four readings. This example also applies to a
nonlinear model with access to every counter in the report.

Three pairs that split at 16 ms have complete reports in common.
The other two are `gcc-packed/131072` and `gcc-split/131072`.
Each has three disjoint matches. Counting each observation at most
once per deadline gives a lower bound of **10 wrong readings**,
four plus three plus three. Only the first example forces one
unanimously wrong input decision. A failure elsewhere in a submission
can still decide the whole submission.

## Results for all layouts

Ten of the 20 pairs had a gap of at least 1.25× on both native
CPUs. The spread mapping was slower in all ten. Eight comparisons
of the two mappings at a common deadline gave opposite settled
verdicts. Each client separated just one of those eight on every
reading. An arbitrarily small difference can win the direction
test, so we report the threshold test alongside it.

| Client | Direction out of 10 | At least 1.25× out of 10 | Median error factor | 95th percentile | Within 1.30× out of 40 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Installed v15r1 | 6 | 3 | 2.399 | 4.807 | 5 |
| Original direct | 5 | 3 | 2.401 | 4.814 | 5 |
| Signed loop direct | 4 | 3 | 2.401 | 4.814 | 5 |

The timing factor takes the worse of the two first predictions
relative to the native mean, in either direction. The installed
worker underestimated the worst case, `gcc-split/524288/spread`,
by 5.04×. Comparing the two implementations on the same input is
easier. The installed worker ordered the packed and split methods
correctly in all seven clear comparisons, with 17 of the 20 method
ratios within a factor of 1.30.

After excluding ten mixed input decisions and one mixed submission,
all three clients missed 43 timeouts among 310 input decisions and
seven among 31 submission decisions. All four readings agreed on
those errors. No client added a false timeout. These 40 cases come
from one deliberately selected problem.

For 160 complete runs per method, the worker used 2.676 CPU seconds
in native mode and 14.678 seconds with v15r1, a factor of 5.49.
The direct clients used 15.788 and 15.313 CPU seconds respectively.
They ran on different CPUs from the worker. These figures include
process startup and reflect the load on a shared host.

## Reproduce

The [registration](trial_keyslots.py) binds the programs and inputs
to their expected output. The [scorer](trial_slot_layout.py) aligns
the 1,920 native launches, 160 installed reports and 960 direct
launches by their registered identities. Each direct comparison uses
two readings of each client between groups of four native runs.
The [regression test](test_trial_slot_layout.py) also compares the
eight complete measurement objects without hashing them.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_keyslots \
  experiments.locality.test_trial_keyslots experiments.locality.test_trial_slot_layout
python3 -B -m experiments.locality.trial_slot_layout > slot-layout.json
python3 -B -m experiments.locality.trial_counters row-keyslots > slot-counters.jsonl
```

Inspect `layouts` for the four observations on each side and the
limits with opposite verdicts. The direct clients have no installation
receipt. Native judging remains authoritative.
