# Segment-relative live entries

With the work clock that Aonohako judges with (`-live_work_v1`, `-rep_bytes`,
`-cpuid_profile x86-64-v2`), every block entry used to spill two registers, load
the thread's state pointer into R11 and checkpoint the countdown before counting
it down: thirteen instructions per block. The candidate keeps the countdown and
the boundary routine's arguments in raw TLS slots and reaches them through the
segment register alone. The fast path is eight flag-free instructions. The
callback still runs at the same entries and charges through the same function.
[Client description](../../client/README.md)

On two CPU-pinned AMD Milan guests the candidate took **30.0% less instrumented
CPU** over the 80 native confirmation cases (6.02× → 4.22× native). Longer
inputs took 30.7% less; inputs under 30 ms natively took 4.0% less. Every C++
count was identical. Every Rust count moved by the same constant per solver on
both guests, entirely inside the solver's startup reads of `/proc/self/maps`.

## CPU

Child user plus system CPU from `wait4`, the sum over cases of each case's
median of three repetitions. "Short" cases took under 30 ms natively.

| Guest | Cases | Native | Baseline | Candidate | Baseline / native | Candidate / native | Candidate / baseline | Median case ratio | Worst case ratio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Primary, long | 36 | 12,407.9 ms | 73,881.3 ms | 51,198.3 ms | 5.954 | 4.126 | 0.693 | 0.788 | 0.935 |
| Primary, short | 44 | 246.3 ms | 2,334.0 ms | 2,241.7 ms | 9.477 | 9.102 | 0.960 | 0.972 | 0.998 |
| Primary, all | 80 | 12,654.2 ms | 76,215.3 ms | 53,440.0 ms | 6.023 | 4.223 | **0.701** | 0.936 | 0.998 |
| Repeat, long | 36 | 12,373.9 ms | 73,737.4 ms | 51,028.4 ms | 5.959 | 4.124 | 0.692 | 0.819 | 0.932 |
| Repeat, short | 44 | 252.1 ms | 2,354.8 ms | 2,257.5 ms | 9.342 | 8.956 | 0.959 | 0.974 | 1.000 |
| Repeat, all | 80 | 12,626.0 ms | 76,092.2 ms | 53,285.9 ms | 6.027 | 4.220 | **0.700** | 0.932 | 1.000 |

No case took more CPU with the candidate. The short cases are dominated by
runtime start, block translation and the remaining per-block work, so they
gain least. [Summary](results/summary.json) ·
[Primary rows](results/primary.json.gz) · [Repeat rows](results/repeat.json.gz)

## Counts

All 240 C++ runs per guest (40 cases × 3 repetitions × 2 clients) produced the
same instruction count for both clients and every repetition. All 40 Rust
cases produced a count that differs from the baseline by a constant per solver
(−4,964 to −5,101), the same on both guests and for every input of a solver.

The Rust solvers are dynamically linked. Before `main`, the standard library
asks glibc for the main thread's stack (`pthread_getattr_np`), which reads and
parses `/proc/self/maps`. Those lines describe the runtime's and the client's
own mappings, so the work counted while parsing them follows the client's
memory layout. Two checks locate the whole difference there:

- A per-syscall dump of the settled count for `expanded-native-rice-1` agrees
  for the first 47 syscalls. It first differs at a `read` of the maps file
  descriptor, and after the last such read the difference is the final
  −5,047, unchanged through exit. [Syscall counts](results/rice-syscall-counts.json)
- [`maps_control.py`](maps_control.py) runs a dynamically linked C fixture.
  Without the glibc call, the baseline, the baseline with a 64 MiB runtime
  heap reservation and the candidate count the same 120,099,165 instructions.
  With the call, even the baseline's own count moves with its heap reservation
  (+619), and every Rust solver's first case moves by +213 to +281 under the
  larger reservation. [Control results](results/maps-control.json)

## Protocol and reproduction

Each guest was a fresh Seoul `n2d-standard-4` with one thread per core, AMD
Milan (EPYC 7B13), Debian 12 and no service account. Both clients were built
on each guest from the same sources with GCC 12.2 against the prepared
DynamoRIO 11.3.0-1 runtime. Their SHA-256 digests are recorded in each capture
and were identical on both guests. The harness pinned every child to CPU 1,
disabled address randomization so both clients saw the same application
layout, copied both clients to paths of equal length and rotated the arm order
every case and repetition. Every run reproduced the registered stdout and every
metered run produced a complete, valid record checked by the reference collector.

```sh
python3 -B experiments/tls_live_entry/prepare.py /tmp/tls-payload
python3 -B experiments/tls_live_entry/bench.py --payload /tmp/tls-payload \
  --sdk toolkit/sdk/DynamoRIO-Linux-11.3.0-1 --baseline baseline/libdurante.so \
  --candidate build/libdurante.so --cpu 1 --repeats 3 --output /tmp/run.json.gz
python3 -B experiments/tls_live_entry/summarize.py /tmp/tls-payload /tmp/run.json.gz
python3 -B experiments/tls_live_entry/maps_control.py --sdk toolkit/sdk/DynamoRIO-Linux-11.3.0-1 \
  --baseline baseline/libdurante.so --candidate build/libdurante.so --payload /tmp/tls-payload
```

`prepare.py` exports the registered expanded confirmation panel and builds its
ten native solvers with Aonohako's compile flags: static `-O2` GNU C++20 and
`rustc -O` for edition 2024. The syscall dump used both clients with one extra
line in `pre_syscall` that appends the syscall number and the settled count to
a file; it is not part of either client.

The relocation path, which these programs never reach, is covered by
`tests/test_client_replay.py`: it stops the emitted entry at every instruction
boundary either path reaches, restores the stop twice and re-enters the block,
and requires exactly one charge.

## Flag-dead entries

A block whose arithmetic flags are dead at its entry can take a shorter entry
that writes them: compare the countdown with zero, branch, subtract the count
in place and clear the write word. A block qualifies when one of its first four
instructions overwrites all six flags and nothing before it can fault, leave
the block or read a flag. [Rule and reasoning](../../client/README.md)

The same harness compared it with the segment-relative entry above on two
further runs of the same guests. The baseline here is that entry
(`f7d81bc0…`), the candidate `ddbd04c8…`.

| Guest | Cases | Baseline | Candidate | Candidate / native | Candidate / baseline | Median case ratio | Worst case ratio |
|---|---:|---:|---:|---:|---:|---:|---:|
| Primary, long | 36 | 51,351.5 ms | 43,506.6 ms | 3.511 | 0.847 | 0.910 | 1.027 |
| Primary, short | 44 | 2,239.5 ms | 2,221.4 ms | 9.118 | 0.992 | 1.008 | 1.026 |
| Primary, all | 80 | 53,591.1 ms | 45,728.0 ms | 3.620 | **0.853** | 0.996 | 1.027 |
| Repeat, long | 36 | 51,187.1 ms | 43,466.2 ms | 3.513 | 0.849 | 0.914 | 1.027 |
| Repeat, short | 44 | 2,250.2 ms | 2,232.2 ms | 8.936 | 0.992 | 1.006 | 1.034 |
| Repeat, all | 80 | 53,437.2 ms | 45,698.3 ms | 3.621 | **0.855** | 0.996 | 1.034 |

Total CPU fell another 14.5–14.7%; with the change above, the work clock went
from 6.02× to 3.62× native CPU on this panel. The shortest inputs, which
translate many blocks they run only a few times, took up to 3.4% more CPU:
each new block's first instructions are examined once more, and an analysis-only
build that never takes the new entry cost 0.7% on those inputs. All C++ counts
were again identical; the Rust solvers moved by −84 to +48, constant per solver
on both guests, as described above. [Primary](results/flags-dead-primary.json.gz) ·
[Repeat](results/flags-dead-repeat.json.gz) · [Summary](results/flags-dead-summary.json)

`tests/test_client_replay.py` checks which blocks qualify (including loads,
partial flag writers, variable shifts, conditional moves, divisions and
emulation labels, which do not), runs both paths of the emitted entry and
relocates it at every reachable stop.

## Without a live clock

Measurement requests without `-live_work_v1` (observation and shadow runs)
used the older flat entry, which spills R11, loads the state pointer and checks
the previous charge for a wrap before adding to the count. With the plain
counter they now take the same countdown entries as above. Without a live page
the boundary callback leaves the largest room, so it runs only for a new
thread or after a replay or REP observation. The harness ran with `--no-clock`
against the client of `main` (`2977df50…`); the candidate is `fd89d15e…`.

| Guest | Cases | Baseline / native | Candidate / native | Candidate / baseline | Median case ratio | Worst case ratio |
|---|---:|---:|---:|---:|---:|---:|
| Primary, long | 36 | 5.622 | 3.485 | 0.620 | 0.775 | 0.970 |
| Primary, short | 44 | 9.235 | 9.123 | 0.988 | 1.001 | 1.031 |
| Primary, all | 80 | 5.692 | 3.594 | **0.631** | 0.959 | 1.031 |
| Repeat, long | 36 | 5.631 | 3.504 | 0.622 | 0.813 | 0.964 |
| Repeat, short | 44 | 9.095 | 8.981 | 0.988 | 1.005 | 1.032 |
| Repeat, all | 80 | 5.699 | 3.612 | **0.634** | 0.961 | 1.032 |

All C++ counts were identical. Each Rust solver counted a constant 14,843 to
14,994 more instructions on both guests. Without a live page the baseline
never allocated the boundary routine and its stack; the candidate does, and
the startup `pthread_getattr_np` call parses 129 instead of 125 lines of
`/proc/self/maps`. With `maps_control.py --no-clock`, the fixture counts the
same without that call and 9,952 more with it.
[Primary](results/no-clock-primary.json.gz) · [Repeat](results/no-clock-repeat.json.gz) ·
[Summary](results/no-clock-summary.json) · [Control](results/no-clock-maps-control.json)
