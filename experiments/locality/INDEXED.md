# Counting indexed updates in a single instruction

Indexed recovered the faster method in two of the three Rust histogram
comparisons that [Writeback](WRITEBACK.md) reversed. One short input
still fails. Across ten selected problems, the number of correct
orders with a clear gap rose from 57 to 59 out of 60. With the same
[worker conversion](STARTUP.md), deadline errors fell from 42 to 38
out of 1,501 on each CPU. Native worker time remains authoritative.

## What changed

The compiler can turn a load, an increment and a store into one
`incl` at the indexed address. Writeback missed that update even
when the base and index survived a bounds check. The experimental
client in `experiment/v15-guard-20261217` also recognizes unlocked
32- and 64-bit memory destinations of `inc`, `dec`, `add` and `sub`.
The translation step passes the destination through the existing
address, width and register lifetime checks. A register destination
with a memory source cannot establish a write.

Sampling frequency, minimum observations, page history, exclusions for
repeated pages and prior clearing, and all prices stay fixed. The
[local command](TRIAL_RUN.md) checks the client hash and applies the
same conversion to either build. It uses one launch per input.

## Same keys, different instructions

The [assembly control](PAGE_MARKS.md) fixes the sequence of 2,048
keys and checks every output word and the instruction count. It
crosses two visit counts, two spacings, fresh or cleared memory and
split or single-instruction subtraction. For each of the 16 cases,
each CPU ran eight native launches and two per client, 384 in total.
The table shows native medians on CPUs 0 / 2 and **raw** estimates
in ms for single-instruction subtraction with 4,100-byte spacing.

| Visits | Initial state | Native | Writeback | Indexed |
| ---: | --- | ---: | ---: | ---: |
| 32,768 | Fresh | 6.446 / 7.150 | 1.272 | 7.159 |
| 131,072 | Fresh | 7.334 / 8.129 | 1.409 | 7.337 |
| 32,768 | Cleared | 7.088 / 6.725 | 3.015 | 3.015 |
| 131,072 | Cleared | 7.371 / 6.650 | 3.159 | 3.159 |

Only the two fresh, sparse, single-instruction cases changed. All
four readings per client agreed on those cases. The remaining 14
cases kept their previous estimates. The prior clearing pass prevents
a second charge for these pages, but the cost of clearing the table
itself is still underestimated.

## Comparison with Aonohako

We repeated the direct measurements with both builds on CPUs 0 and 2
for the density, access, transfers and arrays batches. This covers 196
executable/input combinations in 98 method pairs and 4,704 launches.
We reused 9,408 native worker results at eight deadlines from 2 to
256 ms. These four batches target memory behavior. Three contributed
to the original conversion, and the density results motivated this
change. This is a regression comparison on known programs. The other
problems in the 55-problem calibration were not rerun with Indexed.

All six native runs per combination completed at 256 ms. On each CPU
we compared the first estimate with the mean of the two later native
times. A timing or ratio hit requires both CPUs within a factor of
1.30. A clear gap requires the same winner and at least a 1.25×
slowdown on both CPUs. The first native run got all 60 clear orders
right. The positive common conversion preserves order.

For deadlines, the four later native results must agree. This leaves
1,501 of 1,568 decisions. A sole finisher requires exactly one accepted
method and agreement for both. Pairs of numbers show CPU 0 / CPU 2.

| Clock | Times / 196 | Ratios / 98 | Decisions / 1,501 | Missed timeouts | False timeouts | Sole finisher / 102 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First native | 183 | 87 | 1,496 / 1,497 | 2 / 3 | 3 / 1 | 100 / 101 |
| Writeback | 60 | 67 | 1,429 | 71 | 1 | 81 |
| Indexed | 62 | 69 | 1,435 / 1,434 | 65 / 66 | 1 | 84 |
| Writeback projected | 128 | 61 | 1,459 | 21 | 21 | 73 |
| Indexed projected | 131 | 64 | 1,463 | 17 | 21 | 76 |

The projection helps overall deadline agreement but gives fewer
correct sole finishers than the raw estimate. All four net gains in
projected decisions were in the density batch, from 356 to 360 out
of 372. There, correct clear orders rose from 16 to 18 out of 19.

These are the Rust methods at 4,096-byte spacing in ms. Sorting and
merging wins on the worker at every size.

| Cards per team | Worker histogram | Worker merge | Indexed projected histogram | Indexed projected merge |
| ---: | ---: | ---: | ---: | ---: |
| 4,096 | 12.088 / 11.193 | 2.598 / 2.477 | 2.307 / 2.320 | 2.445 / 2.443 |
| 32,768 | 13.772 / 12.786 | 3.616 / 4.008 | 15.261 / 15.269 | 3.923 / 3.923 |
| 262,144 | 17.675 / 18.369 | 12.315 / 13.455 | 18.407 / 18.408 | 12.373 / 12.365 |

The short loop produced too few samples for the 16-visit minimum.
We separately tried observing 64 adjacent updates to establish page
diversity while retaining ordinary samples for the iteration estimate.
We alternated the order of two diagnostic GCC 12.2 `-O1` builds over
24 pairs on CPU 4 with ASLR enabled. The unchanged sampler projected
2.293–2.333 ms, consistently too low. The prototype projected
2.307–15.915 ms and exceeded 8 ms in only 16 of 24 runs. We rejected
it. Neither diagnostic build enters the registered results.

The [Short comparison](SHORT.md) instead counts iterations between
confirmed visits. It recovered the 4,096-card order on both CPUs
and repeated the native worker experiment with the same inputs.

## Cost and repeatability

Across both passes, instrumented CPU time was 70.963 s for Writeback
and 70.664 s for Indexed, 6.71× and 6.68× the native reference.
The first pass alone went from 35.647 to 36.397 s. The measurements
do not establish a speedup. For each combination we compared the
four estimates across both CPUs and passes. Exact agreement rose
from 102 to 107 of 196, while agreement within 1% fell from 175 to
174. The worst ratio fell from 1.02565 to 1.02513.

## Reproduction

From the Durante root in `feat/v15-locality-20261212`, replay the
pinned captures, run the focused tests and export the 1,696 metered
counter records. Aonohako's Go reference matched the Python estimate
for all of them. The Go test covers the raw arithmetic.

```sh
python3 -B -m experiments.locality.trial_indexed > indexed.json
python3 -B -m unittest experiments.locality.test_{trial_indexed,page_marks,trial_run}
python3 -B -m experiments.locality.trial_counters indexed > indexed.jsonl
```

For a fresh measurement use the [verified runtime and clients](TRIAL_RUN.md)
and equal-length absolute client paths. Set `BASE` to Writeback and
`PLUS` to Indexed. The following commands write separate files and
leave the pinned measurements intact.

```sh
for cpu in 0 2
do
  python3 -B -m experiments.locality.trial_indexed --cpu "$cpu" \
    --capture "fresh-cpu$cpu.json.gz" --drrun "$DR" --base "$BASE" --plus "$PLUS"
done
taskset -c 0,2 python3 -B -m experiments.locality.page_marks \
  --capture fresh-marks.json.gz --drrun "$DR" --base "$BASE" --plus "$PLUS"
```
