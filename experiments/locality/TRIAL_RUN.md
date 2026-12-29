# One local measurement with Durante

Run a trusted Linux x86-64 program **once per input** under the
[checked remapping client](https://github.com/seo-rii/durante/commit/07d0878761139af4e671a8e4ef72dbfbcd71a5fb).
The command also recognizes the [remapping](trial_remap_pairs.py) and
[byte cursor](trial_stride_pairs.py) clients,
[Dispatch](DISPATCH.md) and the earlier
[Short](SHORT.md), [Indexed](INDEXED.md) and [Writeback](WRITEBACK.md)
builds for comparisons.
Give it an input file and the exact stdout you expect. The
[command](trial_run.py) validates the output and applies the same
[frozen prices](default_model.py) to every program. It does not need
a native timing or a problem identifier.

This is a diagnostic for local development. The program runs as your
user in the current working directory. Only run code and binaries you
trust. Run the CLI in its own process because the [timer](TRIAL_CLOCK.md)
temporarily makes that process responsible for orphaned children.

## Run

From the Durante root with Python 3.11 or later, set `DR` to the
registered DynamoRIO `bin64/drrun` and `CLIENT` to the bare
`libdurante.so`. The command identifies the client by SHA-256.

| Client | SHA-256 |
| --- | --- |
| Dispatch | `985ec7ebfc2480d55f066aef074687b4f7f46c6095b51f82987698e55570e025` |
| Short | `19c58518e35b148aab0f75500125cf7e2834465f7a2c1f26496f748e459cf2db` |
| Indexed | `9a49c21c567ffc6c7823a9c10ab5f4d6a1bbb258686ee5c004490810a3cbf1ba` |
| Writeback | `45b84e571277778fe7e89bd48235897173c665cf73744f4be38a8637de2c0820` |

All four use the same prices and worker conversion. No case selects a client.
Keep the original DynamoRIO directory layout. The four clients above
require the runtime and core hashes in [model.json](model.json).
The [rebuilt Dispatch pair](PR_RUNTIME.md) uses the same command with
the newer core, its build manifest and its matching bare client.
The [row history client](https://github.com/seo-rii/durante/commit/4ff813d70da5f2832d38174bbf9bc589759dabc8)
also requires this newer runtime and manifest. Its bare release build
has SHA-256 `cf10a6b0008b7e1ed6817dadcdc75ce68089e3ac9a852fffdc5a12e670463f68`.
It follows a loaded index into the next iteration and uses the same
prices on small and large tables.

The [signed-link client](https://github.com/seo-rii/durante/commit/634fbb7a2f923044dd4bbf1835f2a34d3e96132f)
uses the same newer runtime, manifest and prices. It also follows
nonnegative links across a checked loop back edge. Its bare release
build has SHA-256 `28f54edc7eadbf589f755bee984491ac214ccefc0be38434c902747aea44962a`.

The [byte cursor comparison](trial_stride_pairs.py) uses the v15r1
runtime with the same core and manifest as the signed-link client.
Its bare Release library has SHA-256
`749a740abc9df3edc5ed89624f13e0cf87eb6f7c09235725321a8bc894fa1bcb`.
The library recognizes checked lookups with an input cursor that moves
by one 32-bit element or by four bytes. All estimates use the same
frozen prices and worker clock.

The [remapping client](https://github.com/seo-rii/durante/commit/5de75dd9757ae05eb82e3d1fd92dd665303de57c)
uses the same engine and conversion. Its bare Release library has SHA-256
`59f967865167f10659d010cd15df4a0f3b775aaf6322b4e8e274110ff3b78a11`.
It also handles a fixed stack spill after a checked access and a table
lookup that replaces the current input word. Use that one library for
all [comparison inputs](trial_remap_pairs.py).

The [checked remapping client](https://github.com/seo-rii/durante/commit/07d0878761139af4e671a8e4ef72dbfbcd71a5fb)
has bare Release SHA-256
`c1bb67b2040332278e592d20bb5b7dc4304f26e4f428f7e448235d87002e3039`.
It recognizes an additional loop in which an unsigned bounds check
separates the input load from the table lookup and store. Both observed
branches, a four-byte advance and distinct input and table lines are
required. It uses the same v15r1 core, manifest, prices and conversion.

Point `CLIENT` to one library for the entire run. The command never
selects a client by program, input or time limit.
The output is diagnostic only. Keep native decisions for grading.

[trial_run.py](trial_run.py) and [trial_meter.py](trial_meter.py)
check these combinations and the optional timer before starting the guest.
Do not substitute a packaged worker client for a bare diagnostic build.

```sh
python3 -B -m experiments.locality.trial_run \
  --drrun "$DR" --client "$CLIENT" --elf ./Main \
  --case case.in case.out --limit-ms 100
```

Repeat `--case input expected` to run a whole test set. The command
checks the runtime once. Each case still starts
a fresh guest with its own live page and output check. Results are
printed in input order, one JSON object per successful case. The first
failure stops output. Earlier lines stay valid.

```sh
python3 -B -m experiments.locality.trial_run \
  --drrun "$DR" --client "$CLIENT" --elf ./Main \
  --case small.in small.out --case large.in large.out --limit-ms 100
```

Use `--case - case.out` once to read a pipe. Both files may contain
arbitrary bytes. Trailing newlines count. Keep ASLR enabled.

### Try two inputs with the signed-link client

The [nearest XOR solver](xornearest.cpp) generates a
dictionary and queries from four integers. These two registered cases use
the same dictionary. The varying bits in each query change from
six to nine. The example needs a C++20 compiler with static
libraries, the backported runtime and the signed-link library
identified above. Run from the Durante root.

```sh
(
  set -eu
  tmp=$(mktemp -d)
  trap 'rm -f "$tmp"/Main "$tmp"/*.in "$tmp"/*.out && rmdir "$tmp"' EXIT
  g++ -std=c++20 -O2 -static -Wall -Wextra -Werror \
    experiments/locality/xornearest.cpp -o "$tmp/Main"
  printf '9 65536 6 608135816\n' > "$tmp/local.in"
  printf '4002109463 21522\n' > "$tmp/local.out"
  printf '9 65536 9 608135816\n' > "$tmp/global.in"
  printf '3332026907 24830\n' > "$tmp/global.out"
  PYTHONPATH="$PWD:$PWD/tests" python3 -B -m experiments.locality.trial_run \
    --drrun "$DR" --client "$CLIENT" --elf "$tmp/Main" --jobs 2 --limit-ms 32 \
    --case "$tmp/local.in" "$tmp/local.out" --case "$tmp/global.in" "$tmp/global.out"
)
```

The two JSON lines follow the order of the inputs. Read
`worker_projection.estimated_cpu_ns` for the estimate and
`metered.cpu_ns` for the CPU time used to collect it. On a different
toolchain the binary and its estimates can change. See the
[worker comparison](XORNEAREST.md) for the larger dictionaries.

### Several executables on the same files

Use `--also-elf` once for each additional trusted program that should
produce the same answers. Keep the input and answer files unchanged
for the entire run. Standard input is available only with one program.

```sh
python3 -B -m experiments.locality.trial_run \
  --drrun "$DR" --client "$CLIENT" --limit-ms 100 \
  --elf ./Main --also-elf ./Alternative --jobs 2 \
  --case a.in a.out --case b.in b.out
```

The four results cover `Main` on A and B, then `Alternative` on A and
B. Use `sha256.elf` and `sha256.stdin` to identify each measurement.
The command checks the engine, client and prices once and records all
executable hashes before launching a guest. It checks each executable
again before and after each measurement. Every pair still gets its
own guest, output check and live page. Only use trusted programs
that can safely share the working directory.

For four executables on the same input, one invocation used 46.1% less
command CPU than four separate invocations. With eight inputs per
executable the saving was 12.7%. See [the measurements](ELF_COST.md)
for guest CPU time, repeated projections and the tested configuration.

### Independent inputs

By default the CLI runs one case at a time on the lowest logical CPU
allowed by its affinity mask. With `--jobs N` it assigns independent
measurements to free workers on the lowest N allowed CPUs, up to the
number of executable and input pairs. Two independent executables
can run concurrently even with a single input.
Use `taskset -c` to select the available CPUs. For example, if
CPUs 0 and 2 are available, this measures the first two cases together.

```sh
taskset -c 0,2 python3 -B -m experiments.locality.trial_run \
  --drrun "$DR" --client "$CLIENT" --elf ./Main --jobs 2 \
  --case a.in a.out --case b.in b.out --case c.in c.out
```

The job count only controls scheduling. Each measurement uses the
same checked client and model and reports its assigned `cpu`.
Each worker owns and reaps its guest and any orphaned descendants.
The parent prints results in input order. When one CPU finishes it
can start the next file even if another CPU is still busy. In this
mode the CPU assigned to a file after the first round can change
between runs. The estimate still uses the same workload counters
and prices. For a fixed CPU use one job and set affinity.
The parent keeps at most two rounds of cases outstanding, including
completed results waiting to be printed. It waits for all earlier
cases to succeed before reading a pipe or scheduling work beyond
the pipe. A failure stops output at the failed case. The parent waits
for any cases already submitted and discards their later results.
Use the default serial schedule if programs share writable files or
depend on execution order.

Parallelism can reduce total elapsed time for independent inputs.
Host CPU time and memory use can increase. Each guest has its own
resource limits. Use serial measurements to compare host timing
costs without competition between these guests.

### Batch timings

We ran the static GCC decimal parser below with Layout on CPUs 1 and
3. The mixed batch has six short inputs and one 8 MiB input. The
large batch runs the 8 MiB input eight times. Each row reports the
median of eight paired ratios, two jobs divided by one job. The
order of the two commands alternates between pairs. Wall time
covers the entire command. CPU time sums the command and its
descendants.

| Batch | Launcher | Wall ratio | CPU ratio | Identical counters | Identical 5 ms decisions |
| --- | --- | ---: | ---: | ---: | ---: |
| Mixed | Direct | 0.844 | 1.091 | 56/56 | 56/56 |
| Large | Direct | 0.629 | 1.021 | 64/64 | 64/64 |
| Mixed | Child timer | 0.890 | 1.123 | 54/56 | 56/56 |
| Large | Child timer | 0.634 | 1.086 | 63/64 | 64/64 |

All 32 two-job commands finished sooner. Three timer measurements
differed in counters. The largest estimate change was below 0.047%.
These are separate ASLR-enabled launches on a shared host. A single
case still pays for a full instrumented launch.

With Address the same schedule yielded the following ratios.

| Batch | Launcher | Wall ratio | CPU ratio | Identical counters | Identical 5 ms decisions |
| --- | --- | ---: | ---: | ---: | ---: |
| Mixed | Direct | 0.908 | 1.176 | 55/56 | 56/56 |
| Large | Direct | 0.664 | 1.100 | 63/64 | 64/64 |
| Mixed | Child timer | 0.877 | 1.119 | 55/56 | 56/56 |
| Large | Child timer | 0.716 | 1.122 | 62/64 | 64/64 |

Every Address pair also finished sooner with two jobs. The largest
change in an estimate stayed below 0.047%. The speedup depends on
the batch and costs extra host CPU time here.

With Branches and the current launcher, all 32 two-job commands
finished sooner. The largest estimate change was below 0.047%.

| Batch | Launcher | Wall ratio | CPU ratio | Identical counters | Identical 5 ms decisions |
| --- | --- | ---: | ---: | ---: | ---: |
| Mixed | Direct | 0.880 | 1.139 | 56/56 | 56/56 |
| Large | Direct | 0.587 | 0.980 | 63/64 | 64/64 |
| Mixed | Child timer | 0.820 | 1.062 | 54/56 | 56/56 |
| Large | Child timer | 0.639 | 1.087 | 61/64 | 64/64 |

We also kept both CPUs busy with two different schedulers using
the Address client. The earlier one assigned cases to CPUs in rotation.
This version gives the next file to the first available CPU. The
table reports medians over 12 pairs per row, current divided by
earlier. L is the 8 MiB input and S is the first short input.
The four-case pattern uses the first two short inputs.

| Pattern | Launcher | Wall ratio | CPU ratio | Faster pairs |
| --- | --- | ---: | ---: | ---: |
| L, S six times | Direct | 0.739 | 1.018 | 12/12 |
| L, S six times | Child timer | 0.720 | 0.985 | 12/12 |
| S, L six times | Direct | 0.757 | 1.004 | 12/12 |
| S, L six times | Child timer | 0.755 | 1.012 | 12/12 |
| L, S, S, L three times | Direct | 1.046 | 0.997 | 3/12 |
| L, S, S, L three times | Child timer | 1.041 | 0.989 | 3/12 |
| L eight times | Direct | 0.964 | 0.962 | 9/12 |
| L eight times | Child timer | 0.986 | 0.979 | 9/12 |

Alternating files force all large inputs onto the same CPU under
rotation. The four-case pattern already splits them evenly. On that
pattern dynamic assignment took about 4% longer. All 1,056 decisions
at 5 ms agreed, 1,042 pairs of counters were identical and no
estimate differed by as much as 0.047%. Inputs near other deadlines
can still cross a limit.

### Six inputs per executable with the signed-link client

On this host, passing all six cases to one command saved more time
than adding a second job. With one job, batching reduced total wall
time by 54.4% and command CPU time by 54.5%. With two jobs the batch
finished another 23.5% sooner and used 8.3% more CPU than the serial
batch. Each input still ran in a fresh guest.

| Invocation | Total wall seconds | Total command CPU seconds | Metered CPU seconds |
| --- | ---: | ---: | ---: |
| Six separate commands | 541.351 | 300.326 | 95.845 |
| Six cases, one job | 247.044 | 136.712 | 94.557 |
| Six cases, two jobs | 188.901 | 148.093 | 94.563 |

The [wide tries](ROWS.md) and [three new problems](PROSPECTIVE.md)
supplied 16 executables and 96 registered cases. We used both
methods in C++ and Rust for `prefixes`, `districts`, `hullarea` and
`runlength`. Each comparison ran the same six inputs in the same
order. The launcher checked the binary, input and output hashes.
All runs used the signed-link client with the backported runtime,
the default direct launcher and Python 3.11 with `-B -S -P`.

Each executable covered every ordering of the three modes twice.
The first pass covered three distinct orders per executable. A second
pass supplied the other three. Both serial modes ran six times each
on CPUs 5 and 6 per executable. The two-job mode used both CPUs.
The table totals 1,152 inputs per mode. Wall time covers the commands
from launch to exit. Command CPU includes their descendants. The last
column sums `metered.cpu_ns` from the guest measurements. Startup and
verification account for much of the difference between launching
six commands and launching one.

All 192 serial batches finished sooner than six separate commands.
Two jobs finished sooner than one in 161 of 192 batches. The median
paired wall ratios were 0.458 and 0.762, respectively. Other work
ran on this shared host. The timing ratios depend on available CPU
and apply to this local command.

For 30 of 96 inputs all 36 worker projections matched to the
nanosecond. The largest spread, computed as the maximum divided by
the minimum minus one, was 3.90%. Every prediction stayed on the
same side of the 32 ms limit used in the command. Replaying the eight
registered limits per input gave the same decision on all 768
input and limit pairs across repetitions. Those decisions can still
disagree with [native deadlines](PROSPECTIVE.md).

### Child timing

The default command starts each guest directly. If the registered
`/usr/bin/prlimit` is available, it sets the limits and executes the
guest command in the same process. On a missing file, a different
digest or a failed access check the command uses Python's existing
child setup. Both set the same resource limits. It requires no C
compiler. To reproduce the short [timer study](TRIAL_CLOCK.md), build
the same timer once in a private directory and add
`--timer "$timer_dir/timer"` to the command. This option changes the
host timing boundary and limits each child to five seconds.

```sh
timer_dir=$(mktemp -d)
gcc -O2 -Wall -Wextra -Werror -std=c11 experiments/overhead_timer.c -o "$timer_dir/timer"
```

After the last measurement, remove your temporary timer and its
directory. To run the offline unit tests, use
`python3 -B -m unittest experiments.locality.test_trial_run`.

## One invocation for seven inputs

For the initial launch test with Phase, we used one static GCC decimal parser with the first six small
[check inputs](trial_solvers.py) and the 8 MiB size boundary.
All 12 alternating pairs used a prebuilt timer. Running all seven
cases in one command took 27.6% of the wall time of seven commands
at the median paired ratio. The batch finished sooner in all 12.
Each input produced the same counter record and estimate in all
24 executions. This measures end-to-end CLI cost, including Python
startup, on one shared host. Guest instrumentation is unchanged.

A separate comparison moved the shared timer out of the analysis
modules and loaded the assembly fixture builder only for its own test.
Using Python with bytecode writes disabled, the median paired wall time
fell by 30.1% for a single input and 6.6% for seven inputs. The CPU time
outside the instrumented child fell in all 16 pairs at each batch size.
Outputs and simulated 5 ms decisions agreed on all 128 input pairs.
On one very short input a two-instruction difference changed the
estimate from 1,203,413 to 1,203,414 ns. The other 127 pairs had
identical estimates. This timing includes Python and excludes timer
compilation. It depends on system load and existing bytecode caches.

With Feedback, the same 12-pair test using a prebuilt timer gave a
median wall ratio of 0.289 for one command versus seven. In another
12 alternating pairs for each batch size, direct launch took 72.0%
of the wall time of compiling the timer on demand for one input and
86.0% for seven. It finished earlier in 11 of 12 pairs at each size.
The checked outputs, estimates and 5 ms decisions matched for all
96 paired inputs. This includes compiler cost in the old command.
The two host timing boundaries **cannot** be used to infer a speedup
inside the client.

### Direct launch comparison

On CPU 6 a minimal native startup executable took less child CPU
with the verified helper in all 100 alternating pairs. The median
saving was 0.757 ms. End-to-end time fell in 80 of 100 pairs.

For instrumented runs we tested three assembly controls and three
C++ or Rust workloads on a busy host. We repeated the experiment
with the [backport](PR_RUNTIME.md). The first pair per workload warmed both
paths. We then alternated the order for 24 measured pairs each.
Ratios below divide the sum with the helper by the sum with the
fallback. Elapsed time includes collection.

| Dispatch build | Lower child CPU | Median CPU saving | Total CPU ratio | Elapsed ratio | Same projected millisecond |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original on CPU 4 | 95/144 | 0.915 ms | 0.9988 | 1.0157 | 144/144 |
| Backport on CPU 7 | 88/144 | 1.901 ms | 0.8603 | 0.8325 | 144/144 |

On the backport the two Rust workloads used more CPU with the helper,
with ratios of 1.254 for the histogram and 1.049 for the merge. The
helper reduced elapsed time in 77 of 144 pairs. Load and CPU assignment
differed between the two experiments. Compare launchers within a row
only. The tables give no estimate of a runtime patch speedup.

### Reducing startup work

For repeated local commands, [prepare a checked Python cache](CACHE_COST.md#prepare-a-local-copy)
once. In a matched run with the checked remapping client this saved
26.0% of total command CPU for one input and 3.4% for eight. The
eight-input commands took 1.9% longer in total elapsed time. The
experiment measures launcher costs separately from guest CPU time.

The single-input command now loads the archive reader and the live
clock test programs only when used. Its four-field case record is a
named tuple. This avoids loading the Python dataclass and inspection
modules on the standard direct path.

We alternated the two launcher versions in 24 pairs per batch on
CPU 3 with the same Branches binary and `python3 -B`. Each command
started a fresh interpreter. The short command cycled through the
first six inputs. The seven-input command used the mixed batch.
The table shows medians of paired new/old ratios.

| Cases | Wall ratio | CPU ratio | Faster launches | Same counters | Same 5 ms decision |
| --- | ---: | ---: | ---: | ---: | ---: |
| One short | 0.870 | 0.867 | 23/24 | 24/24 | 24/24 |
| Seven | 0.942 | 0.951 | 19/24 | 164/168 | 168/168 |

Across these independent runs the largest change in a simulated
time was below 0.008%. These ratios measure end-to-end CLI cost on
one shared host. The Aonohako worker does not start this interpreter
to collect its measurements.

## Read the result

Each successful case produces one JSON object.

* `estimated_cpu_ns` is the model time for the measured work.
  `estimated_cpu_ms_ceil` rounds it up to whole milliseconds.
  With `--limit-ms`, `simulated_over_limit` is true only when the
  estimate strictly exceeds that many milliseconds. Equality passes.
* `worker_projection` contains the same time and limit fields after
  [one common conversion](PROJECTION.md) for the Aonohako worker. It uses
  the same measurement and has no effect on the top-level estimate.
  The worker still uses native CPU time to judge submissions.
* `metered.cpu_ns` and `metered.wall_ns` describe the cost of the
  instrumented child, including launch and report writes. With
  `metered.launcher=direct`, the child's setup before exec counts
  toward host CPU and its inherited Python memory can affect
  `peak_kib`. With `child_timer`, the C timer launches the guest
  and measures that child separately. Neither time affects the estimate.
* `counters` contains the work, REP, activity and locality observations.
  `candidate`, `model_sha256` and `sha256` identify the client, price
  table, executable, input, checked output and runtime. The timer
  hash is null on direct launches. `sha256.prlimit` identifies the
  helper when used and is null for Python setup or the child timer.
* `authority` is `diagnostic_only`. Both `trusted_verdict_eligible` and
  `installation_matched` are false. The bare client has no worker
  installation identity. This output is not an Aonohako report.

The optional CPU limit affects only the comparison. The instrumented
child has a 180-second wall timeout by default or five seconds with
`--timer`. Both paths impose a 1 GiB address space limit. Expected
stdout can contain up to 2 MiB, including the large answers in the
[paired CPU study](SAPPHIRE_PAIR.md). The reader captures up to that
case's expected length, with one byte to detect extra output on an
empty answer. Stderr stays limited to 64 KiB. Timeout, diagnostic
stderr, nonzero exit, wrong output and inconsistent or interrupted
records cause a nonzero command exit with no estimate for that case. They cannot
produce a simulated timeout verdict.
