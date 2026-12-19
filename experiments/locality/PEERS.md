# Comparing relative speeds with physical CPUs

On 187 registered solver inputs, [Branches](BRANCHES.md), [Address](ADDRESS.md), [Layout](LAYOUT.md), [Traversal](TRAVERSAL.md), [Recurrence](RECURRENCE.md), [Resident](RESIDENT.md), [Cursors](CURSORS.md), [Depth](DEPTH.md), [Overlap](OVERLAP.md), [Footprint](FOOTPRINT.md),
[Traffic](TRAFFIC.md) and [Rotation](ROTATION.md) each picked the faster solver in all 106 comparisons
that Milan and the local EPYC 7B12 separated in the same direction.
With a second Milan boot as the reference, Traversal, Layout,
Address and Branches got 111 of 118 separated comparisons right. The earlier
clients got 112. The native timings change which comparisons qualify.

## Reading the results

Each comparison uses the same stdin and expected stdout for two
executables on one problem. Within each native clock, both runs
must use the same launch boundary. A stable order requires every
timing of the faster solver to be shorter than every timing of
the slower solver on each CPU. For the EPYC comparison, the CPUs
disagreed in one case and left 33 unresolved. The two Milan boots
left 22 unresolved.

The speed ratio divides one solver's time by the other's, using
medians on each native CPU and a single estimate per program on
Durante. A constant clock multiplier cancels. The error factor
divides the larger ratio by the smaller. The 95th percentile uses
nearest rank across **all** pairs, including unresolved orders.

Both passes of each candidate through Recurrence gave the following
results to three decimals.
The control uses the paired direct build of the v15 source.
The last column compares the two actual native clocks on the same
pairs.

| Second native clock | Pairs | Correct stable orders, candidate | Control p95 | Candidate p95 | Milan p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| EPYC 7B12 | 140 | 106/106 | 1.502 | 1.500 | 1.674 |
| Second Milan boot | 140 | 112/118 | 1.279 | 1.272 | 1.052 |
| EPYC 7B12, stricter subset | 117 | 91/91 | 1.507 | 1.514 | 1.704 |
| Second Milan boot, stricter subset | 117 | 96/100 | 1.276 | 1.250 | 1.048 |

Traversal, Layout, Address and Branches retained the two EPYC rows. With two
Milan boots their p95 error rose to 1.317 on both the full set
and the stricter subset. They got 95/100 stricter orders correct.
In the narrow integer loop study the two Milan boots favored a full
table over a carried 16-bit value by 1.27× on both. The estimates
favored the carried value by 1.21×.

The stricter subset removes six input digests used for training or
calibration in the source studies and any source digest used in fitting
the frozen prices. It retains 164 cases. These are historical comparisons
and some pairs reuse cases. One problem accounts for 90 of the 140
pairs. The smaller error relative to the EPYC and the larger error
relative to a second Milan boot describe this sample. They do not
establish general CPU equivalence or reliable time-limit verdicts.

## Reproduce offline

Run these commands from the Durante root.

```sh
python3 -B -m experiments.locality.device_peers
python3 -B -m experiments.locality.device_peers --candidate rotation
python3 -B -m experiments.locality.device_peers --candidate traffic
python3 -B -m experiments.locality.device_peers --candidate footprint
python3 -B -m experiments.locality.device_peers --candidate overlap
python3 -B -m experiments.locality.device_peers --candidate depth
python3 -B -m experiments.locality.device_peers --candidate cursors
python3 -B -m experiments.locality.device_peers --candidate resident
python3 -B -m experiments.locality.device_peers --candidate recurrence
python3 -B -m experiments.locality.device_peers --candidate traversal
python3 -B -m experiments.locality.device_peers --candidate layout
python3 -B -m experiments.locality.device_peers --candidate address
python3 -B -m experiments.locality.device_peers --candidate branches
python3 -B -m unittest experiments.locality.test_device_peers
```

Without a candidate, the [comparison](device_peers.py) uses ordinary
installed measurements as in [the earlier study](DEVICE.md). With a
candidate, it checks the [pinned archive](device_candidates.py) and
[historical registration](device_historical.py) for all 654 cases and
both clients. It matches the 187 solver registrations including source,
binary, stdin, expected stdout and both sets of Milan timings. Local
CPU timings come from [the matched launch](native_clocks.py).
The same [prices](model.json) apply throughout.

The candidate report stores each pass separately in `direct[0]` and
`direct[1]`. Open `base` for the paired control and `plus` for the
candidate. In either arm, `milan_rome` and `milan_boots` contain
`all` and `without_anchor_inputs_or_training_sources`. For each
selection, `speed` measures relative costs and `absolute` measures
individual times. The 40 longer Milan and Sapphire Rapids cases in
the ordinary study have zero matching binary and input pairs in the
654-case archive. The candidate report records that coverage under
`same_elf` and leaves those comparisons unscored.
