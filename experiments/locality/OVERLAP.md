# Independent key streams

In a loop that reads `table[key[i]]`, the second read needs the first
one. Several iterations can still run at once. [Footprint](FOOTPRINT.md)
treated much of this work as a sequence of dependent memory waits.
For 64 scans of 32,768 keys into a 16 MiB range, the measured time
was about 13.5 ms. The estimate dropped from 54.4 ms to 12.3 ms.

## Fixed observation

[Overlap](trial_meter.py) used one bare client with SHA-256
`19183834794e77cf7016741f3f186b5902ca535a2232e5b738a468a4b25497c4`.
The [v15 prices](model.json), raw clock, wire fields and conditions
for an eligible measurement stayed fixed. No program or problem
identity, native timing or limit selects the rule.

The client follows a key read feeding an indexed comparison. After
at least 32 visits with a constant, nonzero key step of at most
64 bytes it can discount overlap between lookups. The direction
can be positive or negative. An interruption or changed step discards
the evidence. Only a matching site and descriptors can reuse the
observation within 1,024 samples.

The floor is 16 cycles for a cold lookup. A wide, irregular scatter
with a long key stream can retain a quarter of the distance cost,
or half if the successor changed at least four times. A short key
stream can fit in cache even if its targets are far apart. A
changing outcome can still add pressure on an ordered target scan.
A span in addresses is only a proxy for the active set of keys.

## Development and first use

The [gather control](GATHER.md) informed this change. Both clients
ran the same registered executable and inputs. These are first
estimates and medians of the remaining seven native readings on
each CPU, in milliseconds. The control is a local build of the
installed source without its worker identity.

| Target range, order, outcome | CPU 0 · CPU 2 | Control | Overlap |
| --- | ---: | ---: | ---: |
| 128 KiB, ordered, mixed | 13.97 · 14.33 | 6.04 | 12.26 |
| 2 MiB, ordered, mixed | 14.09 · 14.27 | 6.77 | 12.40 |
| 16 MiB, shuffled, constant | 13.52 · 13.39 | 49.06 | 12.33 |
| 16 MiB, shuffled, mixed | 21.96 · 21.89 | 50.35 | 18.93 |

The last two cases select exactly the same targets. Overlap charged
120,982 units of `load_delay_x4` in each, down from 729,234 for the
control. Branch outcomes accounted for the remaining difference.
Across the [two earlier array problems](ARRAYS.md) each of Footprint
and Overlap reproduced all nine clear method orders and all 26 clear
changes with the input. All 18 and 34 corresponding comparisons on
[three transfer problems](TRANSFERS.md) also held.

Two tests first ran after fixing the client.

* The [record comparison problem](RECORDS.md) asks for the number
  and maximum length of winning streaks. Computing a result on demand
  involves a second index lookup. The worker separated seven of the
  12 method pairs by at least 25% on both CPUs. Overlap ordered all
  seven correctly. Only one of 12 ratios and four of 24 individual
  times were within 1.30×. It missed both sole winners at fixed limits.
* The [assembly control](CHASES.md) follows one, two, four or eight
  chains at fixed total load and instruction counts. Overlap got
  the one-versus-eight direction right eight times. It reproduced a
  twofold penalty only three times. Increasing a single chain's span
  from 2 to 16 MiB made the estimate *fall* at both visit counts.
  This reversal motivated the [depth check](DEPTH.md).

## Aonohako comparison

For each of 1,108 cases across 32 problems, the worker recorded
three votes per CPU at eight limits, 53,184 votes in all. Each first
CPU time is compared with the later mean on its own CPU at the
largest limit. A first estimate must meet the tolerance on both CPUs.
At each limit, count a decision only when the four later votes agree.
A sole winner requires both solutions to get the correct verdict.
The [installed measurements](INSTALLED.md) used 4,432 separate
ordinary worker requests. Candidate estimates came from direct runs.

| First reading | Clear orders / 289 | Ratios within 1.30× / 554 | Times within 1.30× / 1,108 | Decisions / 8,568 | Sole winners / 279 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Worker CPU | 286 | 454 | 991 | 8,529 · 8,513 | 266 · 262 |
| Installed v15 | 283 | 341 | 334 | 8,027 · 8,027 | 117 · 117 |
| Direct control | 282 | 343 | 324 | 8,026 · 8,025 | 117 · 117 |
| Overlap | 289 | 368 | 423 | 8,179 · 8,179 | 184 · 184 |

Overlap missed 370 timeouts and added 19 on each pass. Of 5,589
decisions at least a factor of two from the reference times, 5,583
were correct. Of the 500 pairs ordered in the same direction on
both CPUs, including small gaps, 442 matched. [Four-way selection](FOUR_BUILDS.md)
and [changes of winner](SWITCHES.md) use different comparisons.

Across all 2,716 direct inputs, 1,550 estimates were identical and
2,664 were within 1% on repetition. Across the interleaved launches
the control used 934.08 CPU seconds and Overlap 990.52 (+6.04%).
The latter was 4.90× the native time adjusted to the same run count.
See also the [earlier candidates](CANDIDATES.md), [long runs](SAPPHIRE_PAIR.md)
and [second native machine](PEERS.md). These are regression checks.

## Reproduce offline

```sh
python3 -B -m experiments.locality.phase_summary --overlap --brief
python3 -B -m experiments.locality.trial_view --overlap overlap.html
python3 -B -m experiments.locality.trial_limits --records
python3 -B -m experiments.locality.chases
```
