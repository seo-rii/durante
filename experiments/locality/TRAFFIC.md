# Kernel transfers and scattered first writes

[Traffic](trial_meter.py) recovered 37 of 42 sole winners on the
[three known memory and input problems](ACCESS.md). [Rotation](ROTATION.md)
recovered eight. On [three new problems](TRANSFERS.md), Traffic
recovered all 18 sole winners for buffered output and none of the
14 for visited sets and table initialization.

## One fixed client

All programs used one untagged library. Its SHA-256 was
`9c94f8e405cd85c990a94833e2a651c99362eca866a88f5ac7f1f1023243fc75`.
It keeps Rotation's arithmetic and the v15 [prices](model.json).
No problem identifier, reference time or deadline enters the estimate.

* After one successful nonempty transfer in each direction per thread,
  each additional read contributes nine units of `load_delay_x4` and
  each additional write contributes fourteen. Waiting, failed calls
  and EOF add nothing.
* A loop updating the same indexed word it just read can reveal
  scattered writes. The client samples page offsets from a fixed
  base and looks for jumps in both directions. It estimates a
  minimum cost from the dispersed span, bounded by the number of
  visits. A recognized sequential write overlapping the span
  suppresses this charge.
* The estimate uses the larger of this minimum and the existing
  delay, then adds transfers within the shared cap of 2,048 units
  per sample. These changes leave the online work count intact.

The [buffer](BUFFER_OPS.md) and [first write](TOUCHES.md) controls
informed the change. We froze Traffic before measuring the new
problems and the [scattered writes control](SCATTER.md).
The control client is a local build of the installed source without
its source note. Both direct clients used the [child timer](TRIAL_CLOCK.md).

## Controlled loops

Count a slowdown when the median of eight native runs on each CPU
gives the same slower variant by a factor of at least two. Credit
a detection only if the first estimate on each CPU reproduces both
the direction and the twofold gap.

| Change | Direct control | Traffic |
| --- | ---: | ---: |
| Transfer chunk size | 0/6 | 4/6 |
| Read vs read and write back | 0/6 | 6/6 |
| Low sixteenth vs entire span | 0/6 | 4/6 |
| Adjacent table sizes | 0/10 | 6/10 |
| Adjacent page counts in a fixed 64 MiB table | 0/8 | 0/8 |

The seven-instruction transfer loop exhausted the delay budget.
At 48 KiB, Traffic predicted 11.74 ms for both one-byte reads and
one-byte writes. The native medians of the seven later runs were
about 27 and 39 ms respectively.

With 262,144 indexed updates to just 16 pages spread across at
least 60 MiB, Traffic predicted 46.32 ms against 1.15 and 1.26 ms
on the two CPUs. Computing a pointer before the same update
gave 1.74 ms even when all 16,384 pages were written. These errors
go in opposite directions. A global change of clock speed cannot
fix both.

## Aonohako worker

The worker collected 50,112 native votes on 1,044 cases from 29
eligible problems. All cases finished at the highest limit. The table
compares the first reading on each CPU with the mean of the two
later native times there. A clear order needs the same winner by
at least 1.25× on both CPUs. Ratios and individual times must be
within a factor of 1.30 on both. Each batch uses its original
[deadline grid](TRIAL_LIMITS.md).

For each case and deadline the four later votes must agree. A sole
winner requires opposite unanimous verdicts for two methods at
that deadline. The final two columns give separate counts for
CPUs 0 and 2. [Installed v15](INSTALLED.md) uses the worker's
ordinary measurements. Traffic and the control use direct estimates.

| Reading | Clear order | Method ratio | Time | Decisions of 8,075 | Sole winners of 270 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First native | 270/273 | 427/522 | 933/1,044 | 8,038 · 8,021 | 258 · 253 |
| Installed v15 | 267/273 | 322/522 | 325/1,044 | 7,578 · 7,578 | 112 · 112 |
| Direct control | 267/273 | 323/522 | 315/1,044 | 7,575 · 7,576 | 112 · 112 |
| Traffic | 269/273 | 348/522 | 411/1,044 | 7,687 · 7,687 | 167 · 167 |

Each Traffic reading missed 369 timeouts and added 19. Where the
two reference times lay on the same side of a lower deadline by
at least a factor of two, both estimates matched 5,238/5,265
decisions. In the closest group they matched 288/483.

Traffic followed all 16 clear [changes of winner](trial_switches.py)
across eight distinct executable pairs. Choosing among [all four
builds](trial_ranking.py) gave the exact fastest on both CPUs for
144/261 inputs, including 50/51 with a clear lead. The largest
penalty was 3.93× on the [initialized table](PREFILLED.md).

## Cost and repeatability

The two clients repeated 45 earlier studies, covering 2,524 cases.
The 48 new program cases and 24 new assembly cases brought the total
to 2,596. Across four Traffic runs per case, the estimates were
identical in 1,463 cases. The largest divided by the smallest was
at most 1.01 in 2,542. Including startup, Traffic used 911.46 CPU
seconds against 857.01 for the paired control (+6.35%). Its cost
was 4.66× that of the corresponding mix of native medians.

The [separate historical replay](CANDIDATES.md) matched all 624
unanimous Milan decisions on both passes. On the third group,
173/187 times were within 30% on both boots. These experiments
are diagnostic. The native worker still decides the verdict.

```sh
python3 -B -m experiments.locality.phase_summary --traffic --brief
python3 -B -m experiments.locality.trial_view --traffic traffic.html
python3 -B -m experiments.locality.trial_switches --traffic
python3 -B -m experiments.locality.trial_ranking --traffic --brief
```
