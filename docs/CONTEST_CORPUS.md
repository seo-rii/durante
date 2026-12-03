# Contest corpus

`tests/contest_corpus.py` runs contest-style submissions the way a judge would:
real problems with large inputs, in the languages and with the runtime flags a
judge uses, natively and under every `durante run` mode.

## Problems and languages

`tests/contest/problems.py` generates each input deterministically and solves
it with an independent reference solver.

| Problem | Work |
| --- | --- |
| `bfs_grid` | BFS on a 2000x2000 grid |
| `dijkstra` | Dijkstra with a priority queue, 200,000 nodes and 600,000 edges |
| `lcs` | Longest common subsequence DP, 8000x8000 |
| `fenwick` | 700,000 point updates and range sums |
| `kmp` | KMP over a 20 MB text |
| `sort_bs` | Sort and 500,000 binary searches, with heavy I/O |
| `deep_dfs` | Recursion to depth 1,000,000 on a path graph |

Use `--problem dijkstra_heap` to run those Dijkstra submissions on a second graph shape.
The lite input has 12 pivots and 2,048 sinks. Full uses 32 pivots and 8,192 sinks.
Every pivot improves every sink's tentative distance before the first sink is finalized.
A submission that inserts an entry for each improvement creates 22,528 stale sink
entries in lite and 253,952 in full. The answer comes from a forward pass over the DAG.
Select `--tier lite` to give every selected runtime the same input.

Each problem has a submission in C++ (`g++` static and dynamic, `clang++`),
Rust, Go, Java, JavaScript (Node), Python (CPython and PyPy), Ruby, Perl, PHP
(with and without the tracing JIT) and Lua. Java and Node use the flags of a
judge (aonohako's, with more heap). The default `java` cells keep the Java
21 launcher's `-XX:-UseCompressedClassPointers`. Select `--lang java-cds` to
exercise Aonohako's `java21_cds: 1` runtime profile with the same limits.
Select both languages to compare them on the same inputs. Their rows and
summaries have distinct `lang` values. Interpreters get a smaller "lite" input so
that every cell finishes in seconds. `deep_dfs` recurses on a thread with a
512 MiB stack where the runtime needs one (Java, PyPy, Rust, Ruby). Node uses
`--stack-size`, and Lua uses an explicit stack. Every run has an unlimited
`RLIMIT_STACK`, as aonohako sets the hard limit.

To inspect HotSpot's native startup configuration for a selected Java submission, add
`--hotspot-config`. This command measures LCS with both Java profiles on CPU 1.

```sh
python3 tests/contest_corpus.py --native-only --output-dir NEW_DIR \
  --problem lcs --lang java --lang java-cds --tier lite --cpus 1 --hotspot-config
```

After the timed panel finishes, each built Java cell runs its launcher with the
same options, class path, environment, CPU affinity, stack and ASLR settings.
The diagnostic requests final VM flags, system settings and the Java version.
The cell's `hotspot_config` summary records its command, resolved launcher
digest, active GC flags, heap and young-generation sizes in bytes, and available
ISA settings. When `ActiveProcessorCount` is `-1`, the VM chooses the count.
`effective_cpu_count` records the count shown in the system settings. Unreported
flags and counts are `null`. The summary links the full combined output and its
SHA-256. A failed, unsupported or incomplete probe has its own status. The
diagnostic starts a separate native JVM and preserves the submission results.

Erlang/OTP has submissions for all seven problems. Select `--lang erlang` to
use the installed default emulator, or `--lang erlang-emu` to exercise an OTP
installation with the `emu` interpreter. Both compile the same source with
`erlc` and run one normal scheduler. The harness queries the installed `erl`
once, then starts that installation's native `erlexec` in every measured mode.
The interpreter cell checks the selected flavor at startup. An installation that provides only the JIT can run the
default Erlang cells. The two flavors are opt-in and get separate result rows.

Pass `--tier lite` or `--tier full` to give every selected language the same
generated input for each problem. For example, the following runs 28
submissions on one available logical CPU. Each must return the independently
generated answer byte for byte.

```sh
python3 tests/contest_corpus.py --native-only --output-dir NEW_DIR \
  --cpus 1 --tier lite --lang java --lang erlang --lang pypy --lang node
```

The native pass requires the selected language tools on `PATH`. To check the
instrumented modes, remove `--native-only` and supply the SDK, client and
runner paths shown below. A native pass verifies output. Assessing Cloud Run
clock accuracy requires comparing Cloud Run estimates with native CPU time for
the same submissions and inputs on a CPU-pinned reference host.

## Modes and checks

| Mode | Requirement |
| --- | --- |
| `native` | Exit 0 with the reference output |
| `durante` | Complete, valid measurement and the reference output; repeated 3 times for native code |
| `budget-large` | `--work-budget` at 4x the measured work: `within_budget`, observed at `terminal`, receipt equal to the measurement |
| `budget-half` | Half the measured work: stopped live (exit 123, `work_budget_exceeded`) with a receipt above the limit and no complete measurement |
| `latency` | `--latency-bound`: complete and valid, bound at least 4x the instructions |

Repeated counts must be equal for static C++, and with `--no-aslr` also for
dynamically linked C++ and Rust: ASLR moves dynamically linked code by a few
instructions. The count with `--latency-bound` must equal the plain count for
the same code, except for Rust. Its start-up parses `/proc/self/maps`, which
also lists the runtime's mappings, and the larger instrumented blocks take a
few more code-cache units (see LATENCY_BOUND.md).

CI runs `bfs_grid` and `deep_dfs` in seven languages with `--no-aslr`.

```sh
python3 tests/contest_corpus.py --sdk toolkit/sdk/DynamoRIO-Linux-11.3.0-1 \
  --client build/libdurante.so --runner-bin target/release/durante \
  --output-dir NEW_DIR [--problem P ...] [--lang L ...] [--no-aslr]
```

## Results

Each new `results.json` has a top-level `host_profile` shared by all rows,
including the initial file written before the first cell. A short probe runs
once with the submissions' `taskset` list and `--no-aslr` setting. It records
its effective affinity, the Linux kernel, architecture, process personality
and the model, stepping, microcode and kernel-reported ISA flags of each
selected logical CPU. `settings.cpus` retains the requested CPU list. Older
schema-1 archives lack `host_profile`. A new archive with `host_profile.error`
records a failed probe. In both cases the CPU profile is unknown.

Per-run `minor_faults` and `major_faults` come from the same Linux `wait4`
observation as the CPU times. In a native row they cover the launched process
and any descendants whose usage it reaped. In an instrumented row they also
include the supervisor and instrumentation. Older archives omit both fields.

When comparing exact instruction counts across archives, check the CPU models
and flags across their effective affinity sets. Even static C++ can select a
different glibc routine on a CPU with different SIMD features. Matching profiles
describe a similar CPU configuration. Establishing physical machine identity
or the CPU on which an instruction ran requires separate evidence. Check the
target binary, input, runtime, libraries, dispatch settings and ASLR independently
when attributing a count difference.

The full matrix (7 problems x 14 languages x 5 modes, 546 runs) ran on two
CPUs of a Linux x86-64 guest with GCC 13.3, Clang 18, Rust 1.97, OpenJDK 21
(`--release 17`), Node 22, CPython 3.13, PyPy 7.3 and PHP 8.3. Every run gave
the reference output, the expected state, a valid measurement and a correct
receipt. Two kinds of count differences were flagged. With ASLR on, repeats of
dynamically linked code differed: by 2 instructions for C++, and by up to
about 3,000 for Rust. These disappear with `--no-aslr`. Rust's count also
differed with `--latency-bound`. The budget-half runs stopped at a median
0.52-0.67 of the full run's wall time.

CPU time of the whole tree relative to native, geometric mean over the seven
problems (minimum of repeats):

| Language | `durante` | `budget-large` |
| --- | --- | --- |
| C++ (g++ static) | 2.4x | 2.6x |
| C++ (g++ dynamic) | 2.7x | 3.1x |
| C++ (clang++) | 2.7x | 2.8x |
| Rust | 2.2x | 2.6x |
| Go | 3.2x | 3.3x |
| Java 21 (`java`) | 8.2x | 9.5x |
| Java 21 (`java-cds`, class data sharing) | 8.2x | 10.2x |
| Node | 7.9x | 8.1x |
| PyPy | 3.7x | 3.7x |
| CPython | 4.5x | 5.0x |
| Ruby | 6.0x | 6.1x |
| Perl | 5.3x | 5.7x |
| PHP | 6.0x | 6.0x |
| PHP with JIT | 6.3x | 5.9x |
| Lua | 4.3x | 4.5x |

The Java rows come from a separate run with the runtime and client of #112
([experiments/java_timing](../experiments/java_timing/README.md)): OpenJDK 21,
the same two CPUs, 5 rotated rounds, minimum, each profile divided by its own
native time. That directory has every sample, the binaries' hashes and the
aggregation command. With main's runtime and client the same run measured
19.9x / 21.1x (`java`) and 19.4x / 21.6x (`java-cds`). The runtime change
(per-page flushing of a JIT's code cache) accounts for almost all of the
difference. On the new runtime, the client's one-move write checkpoint then
cuts the plain `java` time by 14%. These are performance observations; they do
not qualify Java for time-limit verdicts.

The corpus showed two problems, both fixed with it:

- **Deep recursion crashed the runtime.** A recursion that overflowed a stack
  shared by its SIGSEGV handler ended in an internal runtime crash. Node
  without `--disable-wasm-trap-handler` reaches this, since it then has such a
  handler. The runtime patch now delivers SIGSEGV as the kernel does
  (SIGNAL_STATE.md).
- **`--latency-bound` was 5-34x slower than a plain run.** It charged the bound
  through a callback at every block and write. The bound is now charged inline,
  and the CI subset costs 1.05-1.52x a plain run with it: Node `deep_dfs`
  takes 23.7 s of CPU instead of 586.9 s, and CPython `bfs_grid` 4.7 s instead
  of 113.0 s.

The counts of JIT runtimes depend on how fast they run: Java `bfs_grid` counted
1.80e9 instructions in a plain run, 1.51e9 under a budget and 1.21e9 with the
old latency callbacks. Every measurement was still valid.

### Java 17 deep recursion

The OpenJDK 21 measurements above used the original Java `deep_dfs`, which
computed subtree sizes while unwinding one million recursive calls. On hosted
Temurin 17.0.21.1 that program produced the reference output natively in
3.71 seconds. Durante reached its 120-second watchdog in plain mode and its
240-second watchdog with the latency bound. Both runs consumed CPU and
produced no output. The cause of the slowdown in this JVM and instrumentation
combination remains open. [Original CI run](https://github.com/seo-rii/durante/actions/runs/46023913950/job/140590274641)

The current Java solver scores each node on entry by summing the labels of its
ancestors, including itself. Each label then contributes once per descendant,
which gives the same weighted subtree checksum. The input is a path rooted at
one end, so each call recurses to its sole successor and returns immediately.
The input, million-call depth, 512 MiB thread stack, JVM flags and watchdogs
are identical to the original case.

To run the original case in a separate checkout, select its solver and run
the corpus command above with `--lang java --problem deep_dfs --no-aslr`
on JDK 17:

```sh
git show ac0b7b1:tests/contest/deep_dfs/Main.java > tests/contest/deep_dfs/Main.java
```
