# Measuring four executables on the same inputs

Use [`--also-elf`](TRIAL_RUN.md) when comparing implementations of one
problem. Sharing the launcher reduced total command CPU by **46.1%**
with one input and **12.7%** with eight inputs per executable. Each
input still ran in its own instrumented process.

## Where the time went

Each row sums 768 guest runs per command style over both logical CPUs.
In each cell the first value is for four separate commands and the
second for one command with four executables. Times are in seconds.

| Inputs per executable | CLI invocations | Elapsed | Command CPU | Metered guest CPU | CPU outside guests |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 768 → 192 | 1,188.25 → 627.72 | 243.50 → 131.26 | 85.03 → 83.89 | 158.47 → 47.37 |
| 8 | 96 → 24 | 538.38 → 463.68 | 107.08 → 93.44 | 81.01 → 81.39 | 26.07 → 12.05 |

Command CPU includes the CLI and its children. The last column subtracts
the metered CPU reported by each guest. It includes interpreter startup,
file checks and result processing. The savings come mostly from this
work. Guest CPU changed by −1.34% and +0.47% respectively.

For each input selection on each CPU, sum two repetitions per style
before comparing. Command CPU fell in all 96 single-input and all 12
eight-input comparisons. Elapsed time fell in 96 and 11. Guest CPU fell
in 60 and 7. Host contention affected elapsed time, and the two CPU
experiments overlapped. The elapsed column sums command durations.

## Output and deadline checks

All 3,072 guest runs matched the registered executable, stdin and
stdout digests. Replaying the counters with the same frozen prices and
worker conversion reproduced every recorded estimate. Across separate
and combined commands, 718 of 1,536 matched pairs had exactly equal
worker projections. This experiment permits ASLR and ordinary sampling
variation.

For each pair, compare the projections against 12 deadlines from 1
through 2,048 ms in powers of two. A value equal to the limit passes.
Pair first runs with first runs and second runs with second runs.
As a control, compare first and second runs within each command style.

| Inputs | Between styles | Within styles | Comparisons per column |
| ---: | ---: | ---: | ---: |
| 1 | 3 | 3 | 9,216 |
| 8 | 1 | 1 | 9,216 |

All crossings involved the same `pricebook/rust-prepriced/131072/global`
case at 4 ms, with projections from 3.989 to 4.009 ms. The counts measure
repeatability. This study has no native verdict oracle.

## Replay

From the Durante root, run the [reader](trial_elf_cost.py) and tests.
The pinned archives include all command timers and all guest reports.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_elf_cost
python3 -B -m unittest experiments.locality.test_trial_elf_cost
```

The [registration](trial_stride_pairs.py) fixes six problems in
`ids-steps`, `price-flow` and `depot-zone`. Each has four builds and
eight inputs. Test each input separately, then include the full set as
one further selection. Sort the 54 selections by the SHA-256 of their
names. CPU 1 alternates ABBA and BAAB with A denoting four commands.
CPU 3 reverses the selection order and swaps A and B for each selection.
Each invocation uses Python 3.11.2 with `-B -S -P`, one job and a 32 ms
reporting limit. The host was an AMD EPYC 7B12 running Linux
6.1.0-59-cloud-amd64. Measure elapsed time using the monotonic clock and
user plus system time using the change in `RUSAGE_CHILDREN`.

To capture a new run, use the registered toolchains, the
[v15r1 runtime](V15R1.md) and the remapping library identified in
[the CLI guide](TRIAL_RUN.md). Set `DR` and `CLIENT` to absolute paths
and `CASES` to a fresh disk directory. Keep ASLR enabled. Execute
only trusted builds. New timings have their own digests.

```sh
export PYTHONPATH="$PWD:$PWD/tests" CASES DR CLIENT
python3 -B - <<'PY'
import os, subprocess
from pathlib import Path
from experiments.locality import trial_elf_cost as study

root = Path(os.environ["CASES"]).resolve()
root.mkdir()
for key in study.GROUPS:
    specs = study.study.PANELS[key].prepare(root)
    assert specs == study.study.cases(key)
    for spec in specs:
        binary, stdin = (root / spec[k] for k in ("binary", "stdin"))
        assert study.cli.digest(binary) == binary.name
        assert study.cli.digest(stdin) == stdin.name
        target = root / (spec["stdout"] + ".out")
        if not target.exists():
            target.write_bytes(subprocess.check_output([binary], input=stdin.read_bytes()))
        assert study.cli.digest(target) == spec["stdout"]
PY
for cpu in 1 3
do
  taskset -c "$cpu" python3 -B - "$cpu" <<'PY'
import os, sys
from pathlib import Path
from experiments.locality.trial_elf_cost import capture

cpu = int(sys.argv[1])
dr, client, root = (Path(os.environ[k]).resolve() for k in ("DR", "CLIENT", "CASES"))
print(capture(cpu, dr, client, root, root / f"elf-cost-cpu{cpu}.json.gz"))
PY
done
```
