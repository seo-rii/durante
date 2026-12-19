# Selecting a single diagnostic client

We kept the v15 prices and all the original input sizes, votes, compiler
flags and schedules. The unit of selection is an entire shared library.
The meter receives no problem, compiler, solver, case or limit identifier.
The client digests are in [trial_meter.py](trial_meter.py), and
[device_candidates.py](device_candidates.py) binds each pair of captures
to the same library. Each campaign includes 1,920 direct measurements of
the 480 [device cases](COMBINED.md) and 2,616 direct measurements of the
654 [historical cases](HISTORICAL.md). Reuse of the reference data makes
both comparisons development evidence.

## Two ways to reject a change

First check large relative costs and whether a common deadline accepts
only the cheaper solution. Then look for regressions against the old
Milan records. Each column below keeps the same denominator across
candidates. The control row comes from the acquisition paired with the
last candidate. Small differences across acquisitions also appear in
the control, so the archives retain each control run.

| Direct reading | Order / 234 | Ratio within 1.30× / 240 | Found ≥2× / 65 | Kept <2× / 168 | Found ≥4× / 24 |
| --- | ---: | ---: | ---: | ---: | ---: |
| One native run on each core | 222 | 229 | 64 | 163 | 23 |
| Control | 212 | 145 | 61 | 147 | 10 |
| Adaptive | 222 | 158 | 65 | 147 | 16 |
| Unified | 221 | 159 | 65 | 150 | 16 |
| Balanced | 221 | 160 | 65 | 150 | 16 |
| Phase | 221 | 163 | 65 | 150 | 17 |
| Arithmetic | 221 | 163 | 65 | 150 | 17 |
| Feedback | 221 | 163 | 65 | 150 | 17 |
| Rotation | 221 | 163 | 65 | 150 | 17 |
| Traffic | 221 | 163 | 65 | 150 | 17 |
| Footprint | 221 | 161 | 65 | 150 | 17 |
| Overlap | 221 | 162 | 65 | 150 | 17 |
| Depth | 221 | 161 | 65 | 150 | 17 |
| Cursors | 221 | 162 | 65 | 150 | 17 |
| Resident | 221 | 161 | 65 | 150 | 17 |
| Recurrence | 221 | 160 | 65 | 150 | 17 |
| Traversal | 221 | 162 | 65 | 150 | 17 |
| Layout | 221 | 162 | 65 | 150 | 17 |
| Address | 221 | 162 | 65 | 150 | 17 |
| Branches | 221 | 162 | 65 | 149 | 17 |
| [Writeback](WRITEBACK.md) | 221 | 162 | 65 | 149 | 17 |

The order column needs equal direction on both reference cores. The ratio
column counts all 240 pairs, including the six that lack an agreed order.
A threshold hit requires the right category on both observations. Seven
pairs lack an agreed twofold classification.

For the next table, hold out the first vote on each CPU. Use the other
four votes only where unanimous. Each cell gives counts for two separate
readings. A correct bracket requires both decisions around the transition
from timeout to acceptance. The sole-winner column includes all 151
separating limits from 110 distinct pairs. Either a double acceptance
or a double timeout misses that comparison.

| Reading | Decisions / 3,676 | Brackets / 450 | Sole winner / 151 | Wrong Milan decisions / 624 |
| --- | ---: | ---: | ---: | ---: |
| Control | 3,550 / 3,550 | 344 / 344 | 98 / 98 | 0 / 0 |
| Adaptive | 3,569 / 3,570 | 358 / 359 | 116 / 116 | 0 / 0 |
| Unified | 3,589 / 3,588 | 374 / 373 | 124 / 123 | 6 / 6 |
| Balanced | 3,590 / 3,589 | 375 / 374 | 124 / 123 | 0 / 0 |
| Phase | 3,590 / 3,590 | 375 / 375 | 125 / 125 | 0 / 0 |
| Arithmetic | 3,591 / 3,592 | 376 / 377 | 125 / 125 | 0 / 0 |
| Feedback | 3,590 / 3,591 | 375 / 376 | 125 / 125 | 0 / 0 |
| Rotation | 3,591 / 3,590 | 376 / 375 | 125 / 125 | 0 / 0 |
| Traffic | 3,592 / 3,592 | 377 / 377 | 125 / 125 | 0 / 0 |
| Footprint | 3,590 / 3,589 | 375 / 374 | 125 / 125 | 0 / 0 |
| Overlap | 3,590 / 3,589 | 375 / 374 | 125 / 125 | 0 / 0 |
| Depth | 3,590 / 3,590 | 375 / 375 | 125 / 125 | 0 / 0 |
| Cursors | 3,589 / 3,590 | 374 / 375 | 125 / 125 | 0 / 0 |
| Resident | 3,588 / 3,589 | 373 / 374 | 125 / 125 | 0 / 0 |
| Recurrence | 3,588 / 3,589 | 373 / 374 | 125 / 125 | 0 / 0 |
| Traversal | 3,589 / 3,588 | 374 / 373 | 125 / 125 | 2 / 2 |
| Layout | 3,589 / 3,589 | 374 / 374 | 125 / 125 | 2 / 2 |
| Address | 3,588 / 3,589 | 373 / 374 | 125 / 125 | 2 / 2 |
| Branches | 3,585 / 3,586 | 374 / 375 | 125 / 125 | 2 / 2 |
| Writeback | 3,585 / 3,585 | 374 / 374 | 125 / 125 | 2 / 2 |

The CPU first votes matched 3,659 and 3,652 decisions and selected the
sole winner at 141 and 137 limits. On the historical set, 12 split
decisions stay outside the 624. An accepted case at the exact integer
deadline counts as a finish.

Traversal, Layout, Address and Branches missed the same two timeouts on both
passes. A 16-bit edit-distance loop with a carried value took an
estimated 35.300 ms at a 37 ms deadline for size 3,600. The shorter
variant at size 3,584 gave 33.480 ms at a 34 ms deadline. Both native
decisions were unanimous timeouts. The paired control and Recurrence
got both right. See also the [same-CPU comparison](PEERS.md).

* Adaptive tracked addresses and the next branch along short data
  dependencies. It left a gap for comparisons that become visible at the
  successor and for selections written back to an array.
* Unified extended both observations. We rejected it because both passes
  incorrectly timed out six historical cases. Its final 187 historical
  timing checks also fell from 172 to 159 within the original 30% band.
* Balanced separates an ordered comparison of two live values from a flag,
  equality or constant test on a dependent lookup. It preserves recent
  fill evidence when a trace already covers the branch. A selection can
  overlap nearby values that the same scan is updating. This requires
  two confirmed strides, an identified destination and the right direction
  of reuse. The historical timing count recovered to 171. Of 654 paired
  estimates, one moved by more than 1% between passes. The largest change
  was from 1,970,632 to 1,991,634 ns.
* [Phase](PHASE.md) distinguishes independent reads through one pointer
  from serial reads. It recognizes a SIMD reload spanning two stores and
  bounds the amount of a large write that later work can cover. Both
  passes met the historical time check on 173/187 pairs. Of the 654
  paired estimates, 116 changed, all by less than 1%. The largest
  relative change was from 1,727,099 to 1,737,822 ns.
* [Arithmetic](ARITHMETIC.md) adds latency and throughput for
  division and square root in floating-point registers. Both passes
  met the historical time check on 173/187 pairs. One of 654 estimates
  changed by over 1% between repetitions.
* [Feedback](FEEDBACK.md) distinguishes reuse of a scalar result via
  an integer from independent restarts of a short loop. Both passes
  again met the time check on 173/187 pairs. Two of 654 estimates
  changed by over 1%, with a maximum change from 1,412,115 to
  1,430,323 ns. On the 151 local deadlines with a single winner
  it predicted a double pass 20 times and a double timeout six
  times. It never selected the wrong sole winner.
* [Rotation](ROTATION.md) also limits the issue rate of independent
  scalar rotates. Both passes kept the same 173/187 timing score.
  Three of 654 estimates changed by more than 1%. The largest change
  was from 2,145,864 to 2,170,885 ns. Its paired control had one
  fewer ratio within 1.30× than the control in the Feedback acquisition.
* [Traffic](TRAFFIC.md) accounts for transfers to and from the kernel
  and certain scattered first writes. Both passes still matched all 624
  agreed Milan decisions and 173/187 time checks. Of 654 estimates,
  120 changed across passes. All changes were smaller than 1%.
* [Footprint](FOOTPRINT.md) distinguishes repeated uses of a small
  number of pages from broad coverage. The same 173/187 cleared the
  time check on both passes. Of 654 estimates, 131 changed. Only
  one changed by over 1%, from 1,658,374 to 1,634,552 ns.

* [Overlap](OVERLAP.md) recognizes independent lookups with a steady
  key stream. Again, 173/187 passed the time check. Two out of 654
  estimates moved by over 1% on repetition. The largest change was
  from 1,517,952 to 1,502,004 ns.

[Depth](DEPTH.md) retained 221 of the 234 agreed orders and identified
all 65 stable twofold slowdowns. In the historical repeat one candidate
input and two controls moved by more than 1%.

Cursors recovered every stable twofold gap in this replay. It placed
18 of 168 smaller gaps at or above the threshold. The two orders differed
on a deadline and a bracketed pair. In the separate 654-case replay
no control or candidate estimate moved by more than 1% between runs.

Resident kept the 65 clear twofold detections. The paired control
picked 99 sole winners in one pass and 98 in the other, against
125 on both passes for Resident. The two passes for each client
differed in at most two individual decisions by count.

[Recurrence](RECURRENCE.md) detected all 65 slowdowns of at least
2×. As in Resident, it got 125/151 sole winners and never reversed
the winning method at the deadline. Of the 654 earlier cases, three
estimates varied by more than 1% between passes. The largest swing
was 1.757 to 1.791 ms. The control had two such changes.

Traversal changed 123 of the 654 first estimates on repetition.
All changes were within 1%. The control changed 122, including five
outside 1%. A total of 173 of 187 older cases met the 1.30× band by
count on each Traversal pass. These are reused inputs.

[Layout](LAYOUT.md) retained all 65 twofold detections and both
passes recovered 125 of 151 sole winners. On the separate set
of 654 cases, the two readings differed on 117 inputs. Two changes
exceeded 1%. The largest was 1.986 to 1.965 ms on a convolution.

[Address](ADDRESS.md) kept the same number of stable orders,
twofold detections and sole winners as Layout. On the 654 previous
cases, 136 readings changed between passes. Only one change exceeded
1%, from 2.296 to 2.325 ms on a rice input. None of the 123 changes
on the paired control exceeded 1%.

[Branches](BRANCHES.md) kept the same number of correct stable
orders, speed ratios and sole winners as Address. It reported one more
twofold slowdown on pairs below that threshold on both CPUs. The
candidate still missed the same two Milan timeouts.

On the 480 inputs, direct measurements for Balanced used 225.18 CPU
seconds in total versus 215.03 for its control, a 4.72% increase.
Total wall time increased 4.76%. The historical comparison cost 158.04
versus 152.25 CPU seconds. These are instrumentation costs. All native
decision and ratio counts use the estimates from the raw counters.

For Phase the 480-input comparison used 315.23 CPU seconds versus
299.74 for its paired control (+5.17%). Wall time increased by 4.55%.
The historical comparison cost 246.47 versus 241.39 CPU seconds
(+2.10%). The machine also served other work during these captures.
Compare the arms in the same acquisition. Each new pass interleaved
the arms and reversed their order for each case.

| Client | Control CPU, 480 cases | Client CPU | Change | Control CPU, 654 cases | Client CPU | Change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Arithmetic | 307.23 s | 319.78 s | +4.08% | 222.09 s | 230.84 s | +3.94% |
| Feedback | 296.37 s | 314.16 s | +6.00% | 233.54 s | 248.39 s | +6.36% |
| Rotation | 183.02 s | 193.58 s | +5.77% | 162.68 s | 167.97 s | +3.25% |
| Traffic | 227.59 s | 244.72 s | +7.52% | 188.53 s | 199.78 s | +5.97% |
| Footprint | 229.55 s | 244.32 s | +6.43% | 154.12 s | 159.77 s | +3.67% |
| Overlap | 230.99 s | 245.79 s | +6.40% | 162.37 s | 169.88 s | +4.63% |
| Depth | 179.67 s | 185.30 s | +3.13% | 177.42 s | 185.37 s | +4.48% |
| Cursors | 247.20 s | 266.06 s | +7.63% | 202.76 s | 215.52 s | +6.29% |
| Resident | 225.25 s | 242.51 s | +7.66% | 178.79 s | 187.93 s | +5.11% |
| Recurrence | 230.01 s | 250.19 s | +8.77% | 174.80 s | 185.12 s | +5.90% |
| Traversal | 281.67 s | 306.75 s | +8.90% | 197.98 s | 209.33 s | +5.73% |
| Layout | 209.42 s | 224.49 s | +7.20% | 184.79 s | 195.77 s | +5.94% |
| Address | 223.20 s | 238.91 s | +7.04% | 197.24 s | 211.06 s | +7.01% |
| Branches | 203.46 s | 216.98 s | +6.65% | 158.51 s | 166.76 s | +5.20% |
| Writeback | 186.01 s | 202.75 s | +9.00% | 148.29 s | 157.05 s | +5.91% |

In the first group, wall time increased 5.08% with Feedback, 5.72% with Rotation
and 7.12% with Traffic. Footprint added 6.03%. The control
and candidate both used the same compiler and SDK with no worker
installation stamp. The two old sets do not distinguish the newer
arithmetic changes well. See [the held-back problems](FEEDBACK.md)
and [controlled loops](FP_UNITS.md) for more specific comparisons.

## Offline checks

Run from the Durante repository with both compressed captures per
candidate. The loader verifies the full archives, worker and input
registration, client identity, sample divisibility and pricing. The
regression test also keeps the rejected result visible.

```sh
python3 -B -m experiments.locality.device_candidates > candidates.json
python3 -B -m unittest experiments.locality.test_device_candidates
```

See the [paired replay and transfer results](TRIAL_REPLAY.md) for
separate tests across compilers and new problems. The untagged clients
do not qualify for worker verdicts.
