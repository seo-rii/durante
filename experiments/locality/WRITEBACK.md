# Repeated updates to the same memory location

Writeback accounts for loops that load a value, compute its replacement
and store it to the same address. It checks the address across loop
returns before charging for a repeated noncontiguous stride. A changing
stride, an overwritten address register or an intervening unrelated
read can break the observation. The client uses the existing counter
format and [prices](model.json) for every program.

The bare GCC 14 client has SHA-256
`45b84e571277778fe7e89bd48235897173c665cf73744f4be38a8637de2c0820`.
This is a diagnostic build. The [installed worker](INSTALLED.md) still
uses v15 and native CPU accounting determines the verdict.

The [worker clock follow-up](STARTUP.md) tests a common conversion
on two further problems. The local command reports this projection
separately. Counts below describe the original campaign.

## Two problems first measured on Writeback

We fixed the client before running these problems. Each has six inputs,
two methods and two compilers. For each of 48 cases we took three native
worker votes on each CPU at eight limits from 16 to 2,048 ms. At the
longest limit the mean of the two later readings on each CPU supplies
its time reference. An order is clear if the same method is at least
1.25 times as fast on both CPUs. The first estimate on each CPU must
pick that method. Ratios and times must be within a factor of 1.30
on both CPUs.

| Problem | Clear orders | Method ratios | Individual times | Unanimous verdicts matched |
| --- | ---: | ---: | ---: | ---: |
| [Balanced substrings](BRACKETS.md) | 7/7 | 10/12 | 2/24 | 190/191 |
| [Scheduled gates](LANES.md) | 5/5 | 6/12 | 7/24 | 188/191 |
| Both | 12/12 | 16/24 | 9/48 | 378/382 |

The paired control got 10/12 clear orders. On the largest gate input,
both C++ and Rust favored Route at a stride of four bytes and Sweep at
4,096 bytes. Writeback captured both reversals. The size of the C++
penalty remained too small.

| C++ method and stride | Native worker CPU 0 / 2, ms | Control, ms | Writeback, ms |
| --- | ---: | ---: | ---: |
| Route, 4 bytes | 18.28 / 17.93 | 17.40 | 17.40 |
| Sweep, 4 bytes | 24.29 / 22.25 | 28.54 | 28.54 |
| Route, 4,096 bytes | 215.38 / 230.08 | 17.53 | 108.51 |
| Sweep, 4,096 bytes | 19.61 / 18.02 | 21.66 | 21.65 |

Two of 384 case and limit combinations had split reference votes.
Each prediction schedule missed three timeouts and added one. At the
eight limits separating two methods, Writeback selected the sole
finisher five times and passed both three times. The first native
votes got all eight. Even a single multiplier chosen after seeing the
answers could recover only seven of the eight with these estimates.

## Replaying the earlier studies

The first 11 studies completed on kernel `6.1.0-58-cloud-amd64` and
reuse the original [native child timings](TRIAL_CLOCK.md). After the
kernel changed to `6.1.0-59-cloud-amd64`, the remaining 75 studies
ran their full native schedules alongside both clients. Each direct
comparison checks matching CPU model, kernel, logical CPU, launcher,
input, answer and repetition order. Only metered launches contribute
counter vectors. The original worker votes and installed reports
remain fixed across candidates. They provide a separate historical
reference for the simulated times. Avoid comparing the absolute cost
of launching programs across the two boots.

## All 55 worker problems

We compared 1,660 executable and input combinations, including the two
new problems. The native worker cast 79,680 votes at eight limits per
case. Four later votes agreed in 12,894 of 13,280 decisions. The first
vote on each CPU remained available for comparison. The time columns
use the same two-CPU criteria as the new problems above.

| Clock | Clear orders / 446 | Ratios within 1.30× / 830 | Times within 1.30× / 1,660 | Matching verdicts / 12,894 | Sole finisher / 385 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First native vote | 437 | 641 | 1,434 | 12,837 / 12,826 | 367 / 360 |
| Installed v15 estimate | 422 | 472 | 444 | 12,223 / 12,223 | 168 / 168 |
| Writeback estimate | 438 | 515 | 558 | 12,435 / 12,435 | 260 / 260 |

The last two columns show the two prediction schedules separately.
Each Writeback schedule passed 433 cases that timed out and timed out
26 cases that finished. Each installed schedule missed 640 timeouts
and added 31. Two of the 446 clear orders were reversed by a factor of
at least 1.25 on both CPUs. Strong order agreement still leaves large
errors in absolute time. Keep native judging enabled.

Across all 3,496 direct cases, including the development programs and
assembly controls, the two passes on each CPU cost 1,011.83 CPU seconds
for Writeback and 944.74 for the paired control (+7.10%). These figures
measure the extra cost over an instrumented control. The [historical
comparisons](CANDIDATES.md) and [long inputs](SAPPHIRE_PAIR.md) are
separate. The Go counter test matched all 32,664 Python estimates at
nanosecond precision and checked the adjacent positive millisecond limits.

## Instrumentation cost

A separate GCC 12 comparison alternated four builds over 159 cases
from 18 problems, with four passes per build. All 2,544 launches
produced the expected output. Each row compares 636 readings with the
unmodified GCC 12 Writeback build on the same inputs.

| Change | Total CPU change | Wall time change | Different rounded milliseconds |
| --- | ---: | ---: | ---: |
| Shorter path for decoding reads | −0.30% | −0.32% | 7 |
| Check eight entry instructions instead of four | −0.79% | −0.82% | 4 |
| Both changes | +0.32% | +0.28% | 5 |

The baseline itself produced different nanosecond estimates across
passes for 80 of 159 cases. These measurements cannot attribute a
specific difference to either edit. Neither change was adopted.

## Reproduce offline

Run from the Durante root. The [local command](TRIAL_RUN.md) checks
the client identity when measuring a new executable.

```sh
python3 -B -m experiments.locality.trial_worker --arrangements
python3 -B -m experiments.locality.trial_limits --arrangements
python3 -B -m experiments.locality.phase_summary --writeback --brief
python3 -B -m experiments.locality.trial_installed --all
python3 -B -m experiments.locality.trial_view --writeback writeback.html
```
