# CPU placement and shared execution

A second copy of the same program changed measured CPU use much more
than the [Feedback](FEEDBACK.md) estimate. With both copies on reported
SMT siblings, the sum of native reference times rose **58.1%**. Across
all placements and both primary CPUs, 44 of 60 cases produced identical
estimates and 54 stayed within a factor of 1.01. This makes the estimate
useful for comparing work across different loads. It also limits how
well it predicts a deadline on a busy host.

## What ran

The [capture](trial_threads.py) uses all 36 cases from [Paths, Primes
and Rolling](SUSTAINED.md) and 24 from [Common and Connectivity](COMPLEXITY.md).
A case is one executable and input. Every launch runs a fresh,
single-threaded program. In a pair the companion uses the same program,
input and measurement method. These are direct measurements with the
[child timer](TRIAL_CLOCK.md). There are no worker verdicts in this study.

The KVM guest reported an AMD EPYC 7B12, Linux 6.1.0-58-cloud-amd64,
and thread sibling pairs 0/4 and 2/6. The first capture used CPU 0 as
primary and the second used CPU 2. Each of the eight native and two
instrumented visits per case included all three placements.

| Placement | Primary 0 | Primary 2 | Child launches |
| --- | --- | --- | ---: |
| Single | 0 alone | 2 alone | 1,200 |
| Separate | 0 with 2 | 2 with 0 | 2,400 |
| Sibling | 0 with 4 | 2 with 6 | 2,400 |

This gives 6,000 launches across both captures, including 4,800
native and 1,200 instrumented. Each case visits all six placement
orders in its first six native rounds. CPU 2 reverses the order
within each triplet. Both lanes must pass the output and measurement
checks. Only the primary supplies the scored times and estimates.
ASLR stayed on. Affinity refers to guest CPUs. The hypervisor's
physical scheduling and other activity on the machine were uncontrolled.
Single means no companion launched by this experiment.

## Times and order

For each case, primary CPU and placement, take the median CPU time
of native runs 2 through 8 as the reference. Compare the first native
time in that placement, the first native time from single on the same
CPU, and the first Feedback estimate against that reference. Each
time column counts cases within a factor of 1.30 on **both** CPUs.

| Placement | Median vs single | Total vs single | Instrumented cost | Native time | Single time | Feedback time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single | 1.000× | 1.000× | 3.712× | 56/60 | 56/60 | 37/60 |
| Separate | 1.022× | 1.035× | 3.777× | 56/60 | 56/60 | 37/60 |
| Sibling | 1.369× | 1.581× | 3.654× | 60/60 | 17/60 | 17/60 |

The median uses 120 paired ratios, one per case and CPU. The total
divides the sum of those 120 references by the corresponding sum
for single, giving longer programs more weight. Instrumented cost
divides the sum of first instrumented child CPU times by the sum
of references in that placement. This cost never enters the frozen
[price calculation](default_model.py).

Order requires both references to favor the same side with at least
a 1.25× gap on each CPU. Feedback must also pick that side on both.
The ratio column tests the relative time of **all** 30 method pairs,
including close ones, within a factor of 1.30 on both CPUs.

| Placement | Method order | Input size order | Build order | Method ratio |
| --- | ---: | ---: | ---: | ---: |
| Single | 29/29 | 40/40 | 8/8 | 16/30 |
| Separate | 30/30 | 40/40 | 8/8 | 15/30 |
| Sibling | 27/27 | 40/40 | 7/9 | 15/30 |

The first native readings in the same placement and those from single
both got every clear order right. Feedback inverted two clear build
comparisons on siblings. Near ties and changes in which pairs pass
the gap test make the denominators differ.

For each case the following spans divide the highest reading by the
lowest across three placements and both primary CPUs. The native span
uses six reference medians. The estimate and instrumentation cost
each use all 12 primary instrumented readings. The percentiles
summarize 60 case spans.

| Reading | Median | 95th percentile | Largest | Equal | Within 1.01× |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native reference | 1.414× | 2.141× | 2.578× | 0 | 0 |
| Feedback estimate | 1.000× | 1.016× | 1.035× | 44 | 54 |
| Instrumented CPU time | 1.703× | 2.065× | 2.184× | 0 | 0 |

## How much ran together

A barrier releases the timers after both inputs are ready. Let S
be the elapsed time from the earlier outer start to the later outer
finish and a, b the two child wall durations. The lower bound on the
overlapping fraction of the shorter timer interval is
`max(0, a + b - S) / min(a, b)`. Wall time also includes waiting.
For a second estimate, use the two native children's CPU totals
from `wait4`, subtract another 4 µs in the numerator to allow for the
four user and system entries, and cap the fraction at one. CPU
accounting precision and VM scheduling limit this estimate. Neither
measure establishes simultaneous instruction execution.

| Placement | Measurement | Median | Zero | At least half |
| --- | --- | ---: | ---: | ---: |
| Separate | Native wall | 73.0% | 163/960 | 629/960 |
| Separate | Native CPU | 69.3% | 192/960 | 604/960 |
| Separate | Instrumented wall | 96.2% | 1/240 | 238/240 |
| Sibling | Native wall | 82.3% | 91/960 | 745/960 |
| Sibling | Native CPU | 78.8% | 128/960 | 706/960 |
| Sibling | Instrumented wall | 97.7% | 0/240 | 240/240 |

Zero means the calculation cannot establish overlap. Keep all pairs
in the results, including short launches with no measurable overlap.

## Replay

From the Durante root, verify the two pinned archives and recompute
all comparisons without executing guest code.

```sh
python3 -B -m experiments.locality.trial_threads
python3 -B -m unittest experiments.locality.test_trial_threads
```

For a new local capture, use the registered toolchains, the same
reported topology and the [Feedback runtime](TRIAL_RUN.md). Set
`DR` to the registered `drrun` and `CLIENT` to the bare Feedback library.
Only run trusted programs. The timer limits each child to five seconds
of wall time and 1 GiB of address space. Run captures sequentially.
Separate checkpoint directories allow retrying an interrupted capture
from its last complete panel on the same boot.

```sh
set -eu
out=$(mktemp -d)
for cpu in 0 2
do
  taskset -c 0,2,4,6 python3 -B -m experiments.locality.trial_threads \
    --cpu "$cpu" --drrun "$DR" --client "$CLIENT" \
    --checkpoints "$out/panels-$cpu" --capture "$out/threads-cpu$cpu.json.gz"
done
python3 -B - "$out" <<'PY'
import json, sys
from pathlib import Path
from experiments.locality import trial_threads as t
runs = [t.revision.read(Path(sys.argv[1]) / f"threads-cpu{c}.json.gz") for c in t.CPUS]
print(json.dumps(t.score(runs), indent=2, allow_nan=False))
PY
```
