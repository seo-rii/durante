# How one executable scales across inputs

Both [Traffic](TRAFFIC.md) and its paired v15 control reproduced all
100 input orders that AMD Milan and Intel Sapphire Rapids clearly
agreed on. **Traffic still overestimated all seven Bellman–Ford cases
by at least 1.81× relative to the slower native median.** An error
shared by the inputs to one executable can largely cancel in ratios.
[Footprint](FOOTPRINT.md) recovered the time estimates and kept all
100 stable orders in both passes. [Overlap](OVERLAP.md) and [Depth](DEPTH.md) retained both gains.

## What the comparison measures

The [registration](sapphire.py) binds 40 inputs to six original
executables, including 20 C++ cases and 20 Rust cases. Each CPU
contributed seven ordinary Aonohako timings per case. The same direct
Durante estimate is compared with both native clocks. Milan timings
contributed to model development, so this is a regression check.
The [solver comparison](PEERS.md) separately varies the program
while keeping input fixed.

Each pass compares all 114 unordered pairs of inputs to the same
executable. A stable order requires all seven fast readings to beat
all seven slow readings on each CPU in the same direction. Fourteen
pairs remained unresolved. Both clients also got all 79 stable
orders with a strict 10% margin right.

The table gives 95th percentiles of the larger value divided by the
smaller. Time uses 40 individual estimates and native medians. Speed
uses ratios across all 114 pairs, including unresolved orders. Entries
round to the same values in both passes.

| Comparison | Time factor | Speed factor |
| --- | ---: | ---: |
| Control vs Milan | 1.132 | 1.037 |
| Traffic vs Milan | 2.322 | 1.037 |
| Footprint, Overlap and Depth vs Milan | 1.132 | 1.037 |
| Control vs Sapphire Rapids | 1.604 | 1.059 |
| Traffic vs Sapphire Rapids | 1.843 | 1.059 |
| Footprint, Overlap and Depth vs Sapphire Rapids | 1.604 | 1.059 |
| Milan vs Sapphire Rapids | 1.584 | 1.050 |

Only the seven `paths` cases changed by over 5% from control to Traffic.
They repeatedly scan an edge list and update a distance array.
Traffic reported higher `pressure_x128` and estimated 2.03–2.13×
the control time. On `native-paths-7` the native medians were 807
and 1,023 ms. The control gave 906 ms and Traffic gave 1,885 ms.
Many pairs share inputs, so their results are dependent. A correct
order can still yield an incorrect time-limit verdict.

## Rechecking the repeated scans

The [Footprint archive](footprint-long-cpu1.json.gz) uses the same
inputs and executable digests. The earlier result informed this
change. It is a regression test. For an ordered comparison, a short
trace can now establish that the same successor follows repeated
nearby lookups. This leaves room for the CPU to overlap them.
On `native-paths-7`, Footprint gave 906 ms in both passes. Across
the seven cases its median error was 1.122× against Milan and
1.129× against Sapphire Rapids. Across all 40, the largest distance
outside the interval between native medians was under 1.038×.
The control and Footprint used 302.78 and 311.17 host CPU seconds
across the two passes, respectively, an increase of 2.77%. Compare
costs within each experiment because host load changes between them.

The [Overlap archive](overlap-long-cpu1.json.gz) repeats this comparison.
Its two passes agreed with Footprint on all 100 stable pairs, including
the 79 with at least a 10% margin. Fourteen remained unresolved. Median
factors on the seven repeated scans stayed at 1.122× and 1.129×. The
control and Overlap used 327.62 and 353.60 host CPU seconds (+7.93%).

The [Depth archive](depth-long-cpu1.json.gz) also preserved all 100 orders,
the 14 unresolved pairs and the same rounded median factors on repeated
scans. Its control took 318.79 host CPU seconds and Depth took 328.42
(+3.02%).

The [Cursors archive](cursors-long-cpu1.json.gz) has the same 100
stable orders on each pass, with 14 unresolved. The median factors
for paths were 1.122 and 1.129 for the two reference clocks. The control
took 316.27 host CPU seconds and Cursors took 345.24 (+9.16%).

For [Resident](resident-long-cpu1.json.gz), the two path medians
again rounded to factors of 1.122 and 1.129 relative to Milan and
Sapphire Rapids. The control and Resident consumed 331.59 and
363.47 host CPU seconds respectively (+9.61%).

[Recurrence](recurrence-long-cpu1.json.gz) retained the two path
medians at 1.122 and 1.129. The control used 307.07 host CPU seconds
and Recurrence used 344.67 (+12.25%).

[Traversal](traversal-long-cpu1.json.gz) and [Layout](layout-long-cpu1.json.gz)
both matched all 100 stable orders. On both passes the two path
medians stayed at 1.122 and 1.129. Total CPU times in seconds were
347.17 and 361.63 (+4.17%) for the control and Traversal, then
324.53 and 354.40 (+9.20%) for the control and Layout.

[Address](address-long-cpu1.json.gz) matched these orders and the
same path medians in both passes. Its total was 323.97 CPU seconds
compared with 312.22 for its control (+3.76%).

[Branches](branches-long-cpu1.json.gz) agreed on all 100 stable
orders in each pass. Its median errors on the paths problem were
1.122× against Milan and 1.129× against Sapphire Rapids. The control
used 337.74 CPU seconds and Branches used 345.91 (+2.42%).

[Writeback](writeback-long-cpu1.json.gz) retained all 100 stable
orders and the same path medians in both passes. Its control used
246.28 CPU seconds and Writeback used 256.93 (+4.32%).

## Reproduce

From the Durante root, score the [pinned data](traffic-long-cpu1.json.gz)
and run offline checks without executing submissions.

```sh
python3 -B -m experiments.locality.sapphire_pair
python3 -B -m experiments.locality.sapphire_pair --candidate footprint
python3 -B -m experiments.locality.sapphire_pair --candidate overlap
python3 -B -m experiments.locality.sapphire_pair --candidate depth
python3 -B -m experiments.locality.sapphire_pair --candidate cursors
python3 -B -m experiments.locality.sapphire_pair --candidate resident
python3 -B -m experiments.locality.sapphire_pair --candidate recurrence
python3 -B -m experiments.locality.sapphire_pair --candidate traversal
python3 -B -m experiments.locality.sapphire_pair --candidate layout
python3 -B -m experiments.locality.sapphire_pair --candidate address
python3 -B -m experiments.locality.sapphire_pair --candidate branches
python3 -B -m experiments.locality.sapphire_pair --candidate writeback
python3 -B -m unittest experiments.locality.test_sapphire_pair
```

The [scorer](sapphire_pair.py) checks archive fingerprints, schedule,
counter contracts and estimates with one [price table](model.json).
Read `passes[0]` and `passes[1]` separately. In each pass, `base` is
the control and `plus` is the selected candidate. Each includes `all` and `by_problem`.
The second pass reverses case order and swaps the first client on
every case. Across 160 launches, measured host CPU totals were
273.47 s for the control and 292.71 s for Traffic, a 7.03% increase
on this host.

To recheck the original native receipts and rebuild the inputs, set
`AONOHAKO` to a local Aonohako repository. Both Git histories must
contain the commits pinned in the two scripts. Use a private working
directory on an executable filesystem with about 200 MiB free.

```sh
python3 -B -m experiments.locality.sapphire --aonohako "$AONOHAKO"
work=$(mktemp -d)
python3 -B -m experiments.locality.sapphire_pair --aonohako "$AONOHAKO" --prepare "$work/cases"
```

Preparation verifies the pinned generator, solver sources, inputs,
answers and archived ELF files. For a new direct run on trusted
artifacts, set `DR` to the registered `drrun` and `BASE` and `PLUS`
to the corresponding client files with equally long resolved paths.
The collector requires CPU 1, checks both clients and the runtime,
and verifies each complete stdout with a 2 MiB bound. Use the candidate selector from the offline commands above with the
corresponding `PLUS` file. The command scores
the new run and leaves the registered archive intact.

```sh
taskset -c 1 python3 -B -m experiments.locality.sapphire_pair \
  --source "$work/cases" --capture "$work/recapture.json.gz" \
  --drrun "$DR" --base "$BASE" --plus "$PLUS"
```
