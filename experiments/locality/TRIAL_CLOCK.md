# Measuring the native child on its own

How much does the collector affect a CPU reading? In the original
[trials](TRIALS.md), Python forked a child which set limits before
`exec`. Its `wait4` record included CPU time spent preparing that child
and releasing the inherited Python address space. The size of that
address space varied as the collector built inputs. A single startup
correction would miss this variation.

The [C timer](../overhead_timer.c) starts a fresh, small process first.
That process forks the program and reports its child's `wait4` usage.
We discard the outer record. The measured child still sets limits,
executes the ELF, reads stdin and produces output. Its user and system
times, recorded in integer microseconds, add up to the CPU reference.
We also retain elapsed time, peak RSS and the answer digest for checks.

## Launcher cost

[overhead.py](../overhead.py) now lets the trusted C timer set resource
limits on the measured child. The outer Python process used to run
the same setup callback before starting the timer. Dropping that outer
callback preserves the child's limits and the direct launcher's checks.

Across 432 paired calls, the time outside the child's wall measurement
fell in 430. The median saving was 3.684 ms, with 10th and 90th
percentiles of 2.647 and 4.394 ms. This compares nine fixtures on
12 alternating repetitions with four commands each, native, engine
alone, control and Balanced. The median child CPU ratio was 0.999.
REP totals agreed in all metered pairs. The non-Rust instruction
counts agreed exactly. With ASLR enabled the Rust counts varied by up
to 1.05% on the empty fixture. These two launches are separate runs.

For multiple inputs to one ELF the [local command](TRIAL_RUN.md) also
reuses interpreter startup and tool verification. It launches a
separate child for every input. Supply the prebuilt `--timer` to
reproduce this study's timing boundary. By default the command
measures the direct child, including its setup before exec. On a
matching host the [direct launcher](benchmark.py) uses the verified
`prlimit` executable to set the same limits without running Python
after fork. The timed child still owns the whole setup cost. Archived
measurements with the C timer retain the original launch boundary.

For a throughput test, `--jobs N` assigns cases to separate CPUs.
The [batch measurements](TRIAL_RUN.md) compare elapsed time and total
CPU use for the whole command. They also check whether concurrent
execution changes the counters or the decisions. Use serial runs to
compare the host cost of individual cases without this contention.

## Paired launches

For each of the 360 transfer cases and each logical CPU (0 and 2 on
one AMD EPYC 7B12 host), we ran eight adjacent pairs of native launches.
The executable and stdin were identical within each pair. Four pairs
started with each launcher. CPU 2 reversed the starting order.
The table gives medians of the 5,760 paired differences, Python direct
minus C timer, in milliseconds. Compute the total in each pair before
taking its median.

| Program | Pairs per CPU | CPU 0 total | CPU 2 total | CPU 0 system | CPU 2 system |
| --- | ---: | ---: | ---: | ---: | ---: |
| border | 768 | 2.675 | 2.447 | 3.230 | 2.995 |
| digits | 576 | 4.9455 | 5.3605 | 5.317 | 5.7195 |
| ranking | 768 | 5.024 | 5.6675 | 5.711 | 6.2765 |
| islands | 384 | 5.5955 | 5.888 | 5.385 | 5.3735 |
| range_min | 384 | 5.515 | 5.5585 | 5.7375 | 5.083 |

System time accounts for most of the gap. The median peak RSS
difference ranged from 52,740 to 188,566 KiB across these ten groups.
The direct readings below come from this paired acquisition. The
original [client replay](trial_replay.py) preserves its earlier native
readings separately.

## One observation against later native runs

Compare the first native run and the first estimate on each CPU to
the same median of later native runs on that CPU. Use seven later
runs for transfer. We also collected 23,104 native runs with the C
timer for the eleven development studies. Those give nine later runs
for walk, eleven for orbit and seven for each other study.

For each case, use the worse of the two symmetric factors
`max(observation / median, median / observation)`. A factor of 1 is
exact. Each row reports the number of cases within 1.30× on both
CPUs, followed by the median and nearest-rank p95 across cases.

| Cases | Native launcher | Reading | Within 1.30× | Median | p95 |
| --- | --- | --- | ---: | ---: | ---: |
| Transfer | Python direct | One CPU run | 241 / 360 | 1.220 | 1.549 |
| Transfer | Python direct | Balanced | 51 / 360 | 1.772 | 3.423 |
| Transfer | C timer | One CPU run | 266 / 360 | 1.181 | 1.486 |
| Transfer | C timer | Control | 145 / 360 | 1.379 | 2.077 |
| Transfer | C timer | Balanced | 145 / 360 | 1.379 | 2.077 |
| Development | C timer | One CPU run | 1,006 / 1,244 | 1.088 | 1.552 |
| Development | C timer | Control | 388 / 1,244 | 1.492 | 3.089 |
| Development | C timer | Balanced | 743 / 1,244 | 1.245 | 1.864 |

For order, include pairs where the two later medians pick the same
winner by at least 1.25× on **each** CPU. Require the first observations
to pick that winner on both. The ratio test uses **all** pairs, including
those whose winner is unclear. It asks whether the observed ratio of
the two times is within 1.30× of the ratio of their later medians on
both CPUs. All rows below use the C timer.

| Cases | Change | One CPU run, order | Control, order | Balanced, order | One CPU run, ratio | Control, ratio | Balanced, ratio |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Transfer | Method | 92 / 97 | 91 / 97 | 91 / 97 | 118 / 180 | 103 / 180 | 103 / 180 |
| Transfer | Input | 366 / 380 | 371 / 380 | 371 / 380 | 382 / 612 | 407 / 612 | 408 / 612 |
| Transfer | Build | 23 / 27 | 17 / 27 | 17 / 27 | 123 / 180 | 134 / 180 | 133 / 180 |
| Development | Method | 306 / 313 | 242 / 313 | 289 / 313 | 508 / 626 | 208 / 626 | 383 / 626 |
| Development | Input | 536 / 550 | 476 / 550 | 539 / 550 | 1,077 / 1,432 | 913 / 1,432 | 1,091 / 1,432 |

The paired direct launches gave only 64 transfer method pairs with a
clear winner. A one-run CPU reading got 63 right and Balanced got 60.
The C timer reveals more large differences. Even with it, identifying
the winner is easier than estimating the size of a speedup. Of 14
transfer method pairs with a twofold gap on both CPUs, Balanced
identified the slower method **and** its twofold cost in five. One CPU
run did so in seven. Many pairs share cases, and the two CPUs share a
host. These counts describe these samples.

## What changed and how to replay

`trial_clock` handles the original development and transfer archives.
Later batches such as `--workloads`, `--scans` and `--structures` already
use the C timer for native and metered launches. Score these with
[`trial_replay`](TRIAL_REPLAY.md#replaying-one-candidate-across-studies).
For earlier programs in a later campaign, [`phase_replay`](phase_replay.py)
joins new metered runs to the archived C timer references.

[trial_clock.py](trial_clock.py) checks the two capture fingerprints
per suite, timer identity, host, environment, registered command and
input manifests, exact schedule and every output. It replaces only
the native samples before recomputing the scores. The paired control
and Balanced estimates, counters and metered CPU costs stay fixed.
Those metered costs still include the original Python launch path.
Dividing them by these new native times would mix launchers. Use
matched measurements for overhead comparisons. These local timings
do not establish worker deadline behavior or authorize a change to
the installed client.

Run the following from the Durante root for offline scores and checks.
The transfer commands also report paired differences in microseconds
and KiB. The direct option is only available for transfer.

```sh
python3 -B -m experiments.locality.trial_clock transfer > timer-transfer.json
python3 -B -m experiments.locality.trial_clock transfer --direct > direct-transfer.json
python3 -B -m experiments.locality.trial_clock development > timer-development.json
python3 -B -m unittest experiments.locality.test_trial_clock
```

For a fresh acquisition, run a dedicated process pinned to the requested
CPU, for example `taskset -c 0 python3 -B -m experiments.locality.trial_clock transfer --cpu 0 --capture new-transfer-cpu0.json.gz`.
Use an unused path for each suite and CPU. A new capture prints its
digest and leaves the registered replay unchanged.
