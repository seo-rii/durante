# Output calls, visited sets and table initialization

[Traffic](TRAFFIC.md) recovered all 18 comparisons where only the
buffered output method finished within the time limit. It missed all
14 such distinctions on the two table problems. The three problems
used one [fixed client](trial_meter.py) and the ordinary v15
[prices](model.json).
The client SHA-256 was
`9c94f8e405cd85c990a94833e2a651c99362eca866a88f5ac7f1f1023243fc75`.

## First exposure

The [output](WRITECALLS.md), [visited set](VISITSET.md) and
[initialization](PREFILLED.md) studies contribute 12, 24 and 12
executable and input combinations. Each pairs two methods within
each of two compilers. The separate [scattered writes](SCATTER.md)
control adds 24 assembly cases outside these scores.

The [direct timer](TRIAL_CLOCK.md) ran each case eight times natively
and twice per client on each of CPUs 0 and 2, for 1,152 launches.
The reference on each CPU is the median of its last seven native
times. The Aonohako worker used the [same cases](transfers-requests.json.gz)
at eight CPU limits doubling from 2 to 256 ms, with three native
votes per CPU and limit. All 48 cases finished at 256 ms. The worker
reference is the mean of its last two times there on each CPU.

Each comparison uses the first reading per CPU. Both must succeed.
Order requires the same native winner on both CPUs. Clear orders
also require a gap of at least 1.25× on each. The method ratio and
individual time columns count results within a factor of 1.30 of
each reference. The same direct estimates face both references.

| Reference | Reading | Order | Clear order | Method ratio | Time |
| --- | --- | ---: | ---: | ---: | ---: |
| Direct | Native | 19/21 | 18/18 | 23/24 | 47/48 |
| Direct | Control | 14/21 | 13/18 | 6/24 | 10/48 |
| Direct | Traffic | 13/21 | 12/18 | 6/24 | 16/48 |
| Worker | Native | 19/21 | 13/13 | 19/24 | 45/48 |
| Worker | Control | 14/21 | 10/13 | 8/24 | 5/48 |
| Worker | Traffic | 13/21 | 9/13 | 13/24 | 11/48 |

Traffic used 10.39 CPU seconds across its 192 runs against 9.80 for
the control. The cost relative to the same mix of native medians was
4.45×, including startup. All four Traffic readings were identical
for 29 cases and within 1% for 42. Even at that repeatability the
worst direct time error exceeded a factor of 40.

## Aonohako decisions

Of 384 case and limit combinations, 363 had four unanimous later
votes. A sole winner requires a unanimous finish for one method and a
unanimous timeout for the other at the same limit. The 32 such
comparisons cover 13 distinct method pairs. The first readings on
CPUs 0 and 2 are scored separately below.

| Reading | Correct out of 363 | Missed timeouts | Extra timeouts | Sole winners out of 32 |
| --- | ---: | ---: | ---: | ---: |
| Native | 362 · 362 | 0 · 1 | 1 · 0 | 31 · 32 |
| Control | 301 · 301 | 62 · 62 | 0 · 0 | 0 · 0 |
| Traffic | 326 · 327 | 36 · 35 | 1 · 1 | 18 · 18 |

On the 14 remaining splits Traffic passed both methods 13 times
and timed out both once per CPU. Even the best single multiplier
applied to all its estimates could recover at most 19/32 on either
CPU. This [upper bound](device_votes.py) scans the intervals of clock
rates that would separate each pair. No multiplier was applied.

## Replay

Run these commands from the Durante root to score the registered
measurements. The final command includes earlier studies. Look for
`transfers` and `dispersion` in the direct results.

```sh
python3 -B -m experiments.locality.trial_replay --transfers
python3 -B -m experiments.locality.trial_worker --transfers
python3 -B -m experiments.locality.trial_limits --transfers
python3 -B -m experiments.locality.phase_summary --traffic
```
