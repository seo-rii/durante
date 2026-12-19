# Following an integer result between floating-point loops

[Arithmetic](ARITHMETIC.md) improved the cost of division and square
root. On two new problems it recovered every large difference between
methods but reversed 12 of 13 smaller differences. A short computation
can restart with independent data, or its answer can supply the
next input through an integer register. The instructions in the
floating-point body alone do not distinguish the two.

Feedback tracks these conversions through a bounded sequence of block
entries. The observer requires two matching trips through the same
sites and a live register path. It never reads floating-point values.
The client still uses the ordinary counters, instruction clock and
[price table](model.json). Every case uses the same untagged library
with SHA-256
`54ef2627196a8c26a0620c405288748b0210bc7e1a9197a69cfab4a3a5a0908d`.

## Earlier inputs

One [repeat campaign](phase_replay.py) reran the two clients on 30
registered panels, 17,376 instrumented launches. Native times came
from the original stand-alone timer. On the 96 [fractions](FRACTIONS.md)
and [newton](NEWTON.md) cases, 83 first estimates on both cores came
within a factor of 1.30 of their later native references, up from 71.
The preferred method agreed on 36 of 48 comparisons, including all
35 with large gaps. The new observation thus improved times without
solving close calls. Both passes matched 624 of 624 unanimous Milan
deadlines. See the [historical comparison](CANDIDATES.md).

## Eight new problems

We fixed the library before collecting any of these measurements.
Each panel has two methods compiled by two toolchains. The first
native reading and the first estimate on each CPU are tested against
the median of its seven later native readings. Both CPU comparisons
must succeed. A clear gap requires the same order and a ratio of at
least 1.25 on each CPU. The ratio and time columns use a factor of
1.30 in either direction.

| Reading | Same order | Clear method gaps | Method ratio | Clear input changes | Time |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native | 84/94 | 59/59 | 89/98 | 154/154 | 186/196 |
| Control | 82/94 | 59/59 | 54/98 | 154/154 | 99/196 |
| Feedback | 85/94 | 59/59 | 57/98 | 154/154 | 101/196 |

The 4,704 direct launches cover [bookings and sensors](SEQUENCES.md),
[paths, primes and sliding maxima](SUSTAINED.md), [subsequences and
connectivity](COMPLEXITY.md) and [rank queries](THRESHOLDS.md).
The same four readings of the candidate stayed within 1% for 189
of 196 cases. Across all four readings it used 84.18 CPU seconds
versus 78.64 for the control. The ratio to the matched native mix
was 6.56×, including process startup. The [integer controls](INT_UNITS.md)
add 48 cases outside this table.

## Native Aonohako worker

We used the 2–256 ms grid for the first 96 cases and 16–2,048 ms for
the remaining 100. Each case has 48 native launches, giving 9,408 new
votes. Reference times are the means of two later completions at
the top limit on each CPU. All cases completed there. The order and
ratio tests still require success on both CPUs. Decisions use the
four later votes at each limit when unanimous. The two decision counts
are separate first readings, in CPU 0 and CPU 2 order.

| Reading | Same order | Clear method gaps | Ratio | Time | Decisions of 1,546 | Sole winner of 46 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First worker | 77/86 | 53/53 | 90/98 | 183/196 | 1,542 · 1,536 | 43 · 42 |
| Control | 75/86 | 53/53 | 62/98 | 46/196 | 1,462 · 1,462 | 20 · 20 |
| Feedback | 77/86 | 53/53 | 56/98 | 54/196 | 1,462 · 1,462 | 23 · 23 |

Feedback got all 145 clear changes of input right. It missed 83
timeouts and added one. The control had a better ratio score here.
An early reading of native CPU time was much better at reproducing
a pass for just one method.

With the earlier worker cases, 22 problems contributed 924 executable
and input pairs, 44,352 native votes and 7,157 unanimous held decisions.
One of the 23 direct problem families has no UTF-8 worker case.
The groups labelled `all` in [phase_summary.py](phase_summary.py)
cover the short grid only. Add `sustained`, `complexity` and
`thresholds` once each for the following table.

| Reading | Same order | Clear gaps | Ratio | Time | Decisions | Sole winner |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First worker | 362/420 | 232/235 | 376/462 | 822/924 | 7,122 · 7,105 | 169 · 163 |
| Control | 375/420 | 234/235 | 291/462 | 271/924 | 6,766 · 6,765 | 89 · 89 |
| Feedback | 371/420 | 235/235 | 304/462 | 345/924 | 6,817 · 6,817 | 97 · 97 |

Feedback missed 324 timeouts and added 16 on each core. Two predicted
decisions differed between readings. Excluding the top grid points,
both predictions matched 4,646 of 4,652 unanimous limits at least 2×
from the later times. They matched 258 of 442 in the closest band.
See [distance from a deadline](GROWTH.md) and [changes of winner](SWITCHES.md).
These local results do not confer worker installation identity.
The [installed v15](INSTALLED.md) uses a separate binary.

## Replay

Run from the Durante checkout. These commands use the recorded data.

```sh
python3 -B -m experiments.locality.phase_summary --feedback --brief
python3 -B -m experiments.locality.trial_switches > feedback-switches.json
python3 -B -m experiments.locality.trial_view --feedback feedback.html
```

The [next replay](ROTATION.md) uses a single client including the
integer rotate observation on these programs and a fresh set of problems.
