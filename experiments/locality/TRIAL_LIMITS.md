# One estimate against Aonohako worker decisions

[Balanced](CANDIDATES.md) put the faster method first in **104 of 104**
comparisons where the native worker saw a gap of at least 1.25× on
both CPUs. At deadlines where only one method finished, it reproduced
**32 of 57** winner decisions. The first worker runs reproduced
53 on CPU 0 and 48 on CPU 2. Choosing the winner at a time limit
requires both the right order and a gap spanning that limit.

## Later worker batches

From the Durante root, replay [spanning trees](JUNCTIONS.md) and
[string search](SUBSTRINGS.md) offline. Use `--workloads` for
[subset sums](CHOICES.md) and [matrix products](BILINEAR.md),
`--scans` for the [image filter](SCREENS.md) and [ticket queries](TICKETS.md),
`--structures` for [event merges](MERGES.md) and [rectangles](PLOTS.md), or
`--strings`, `--queries` and `--lineage` for the earlier [batches and their original candidates](TRIAL_REPLAY.md#replaying-one-candidate-across-studies).

```sh
python3 -B -m experiments.locality.trial_limits --structures > structures-limits.json
python3 -B -m experiments.locality.trial_worker --structures > structures-worker.json
```

These seven batches use 16, 32, 64, 128, 256, 512, 1,024 and 2,048 ms.
`trial_limits` checks decisions at every deadline. `trial_worker`
compares times at the highest deadline and lists cases without six
completions under `excluded`. The [Seasons](SEASONS.md), [Barriers](BARRIERS.md) and
[Columns](COLUMNS.md) controls have only direct measurements.

For one diagnostic candidate across batches, compare it with ordinary
[installed v15 receipts](INSTALLED.md) and native worker votes.

```sh
python3 -B -m experiments.locality.trial_installed --group structures > structures-installed.json
python3 -B -m experiments.locality.trial_installed --all > installed.json
python3 -B -m experiments.locality.trial_installed --all --submissions > submissions.json
```

The last command evaluates [whole submissions](SUBMISSIONS.md) at
each limit using the four later native votes on each input. A unanimous
timeout on any input decides a failure. A pass requires unanimous
finishes on every input. Other outcomes stay unresolved. The comparisons
below retain the original Balanced experiment and its shorter deadlines.

## Which programs reached the worker?

A case is an ELF and its exact stdin. The inline worker request carries
UTF-8, so [registration](trial_limits.py) accepts a case only if every
input byte survives, including any embedded NUL. The transfer batch
included 96 border, 72 digits, 48 ranking and 32 islands cases. The
remaining 48 ranking, 16 islands and 48 range_min cases stay in the
[direct replay](TRIAL_REPLAY.md). The extension included all 48 cases
each of echo, bundles and closure.

| Batch | Eligible / direct | Native launches | Case × limit | Four later votes agree |
| --- | ---: | ---: | ---: | ---: |
| Transfer | 248 / 360 | 11,904 | 1,984 | 1,885 |
| Extension | 144 / 144 | 6,912 | 1,152 | 1,107 |

On one AMD EPYC 7B12 host with ASLR enabled, the local Aonohako
`/execute` endpoint ran each case natively three times on CPU 0
and three times on CPU 2 at each of
2, 4, 8, 16, 32, 64, 128 and 256 ms. The [schedule](long_worker.py)
keeps the two methods adjacent, rotating deadlines and which method
runs first. Each request uses the registered executable, stdin and
expected stdout. Replay checks the native request digests, receipt
order and response uniqueness.

Both meters used separate [direct measurements](trial_replay.py)
of the same cases. Each uses its first reading per CPU and the
fixed v15 prices for all eight deadlines. An estimate equal to the
limit finishes. No problem, build or deadline selects the meter or
a price. The native worker supplies the reference verdicts. These
untagged clients have diagnostic use only.

## Deadlines and separating the two methods

Reserve the first worker vote on each CPU for comparison. Use a
case and limit as a reference only if the four remaining votes agree.
This excludes 99 transfer and 45 extension decisions. The next two
tables give paired counts as CPU 0 · CPU 2, or forward · reverse for
the meters. Each count uses one reading per decision.

* A missed timeout accepts a case that exceeded the native limit.
  A false timeout rejects a case that finished.
* A bracket requires both the highest unanimous timeout and the lowest
  unanimous finish, in that order. The remaining 26 and 2 cases had
  only unanimous finishes among the available reference decisions.
* A sole winner requires one unanimous finish and one unanimous
  timeout at the same limit for the same input and compiler. Both
  verdicts must match. A pair can contribute more than one limit.

| Batch | Reading | Correct decisions | Missed timeouts | False timeouts | Both bracket ends | Sole winner |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Transfer | First worker | 1,875 · 1,869 | 4 · 6 | 6 · 10 | 214 · 207 | 22 · 18 |
| Transfer | Control | 1,837 · 1,837 | 37 · 37 | 11 · 11 | 178 · 178 | 5 · 5 |
| Transfer | Balanced | 1,837 · 1,837 | 37 · 37 | 11 · 11 | 178 · 178 | 5 · 5 |
| Transfer | Available per reading | 1,885 | | | 222 | 24 |
| Extension | First worker | 1,102 · 1,092 | 2 · 8 | 3 · 7 | 137 · 127 | 31 · 30 |
| Extension | Control | 1,073 · 1,071 | 31 · 33 | 3 · 3 | 108 · 106 | 27 · 27 |
| Extension | Balanced | 1,072 · 1,072 | 32 · 32 | 3 · 3 | 107 · 107 | 27 · 27 |
| Extension | Available per reading | 1,107 | | | 142 | 33 |

All 25 Balanced misses on separating deadlines accepted both methods.
Nineteen came from border, five from closure and one from echo. At
4 ms on `border/262144/16/dense`, for example, all six worker runs
accepted GCC KMP and all six timed out GCC Z. The forward estimates
were 2.434 and 3.110 ms. Counting each pair once and requiring every
separating limit to match, Balanced passed 5 of 24 transfer pairs
and 23 of 29 extension pairs on each reading.

### How much could a different clock fix?

The [bounds](device_votes.py) use the reference outcomes in hindsight.
To separate the methods, one positive multiplier must satisfy
`limit / slow < multiplier <= limit / fast`. Count the largest number
of overlapping intervals. The [monotone bound](monotone_bounds.py)
allows any nondecreasing conversion of the original estimate, keeping
ties together. The last row requires one conversion across both batches.

| Balanced | Correct order | Reproduced | Best one multiplier | Best monotone conversion |
| --- | ---: | ---: | ---: | ---: |
| Transfer (24) | 24 · 24 | 5 · 5 | 19 · 19 | 20 · 20 |
| Extension (33) | 33 · 33 | 27 · 27 | 33 · 33 | 33 · 33 |
| Combined (57) | 57 · 57 | 32 · 32 | 48 · 49 | 50 · 50 |

Each bound applies only to these scalar estimates and these separating
limits. The experiment applies no correction. It leaves open what a
different measurement of the underlying work could achieve.

## CPU time on completed requests

At 256 ms all six requests finished for every eligible case. On each
CPU [trial_worker.py](trial_worker.py) compares the first worker
time, the first [direct C timer](TRIAL_CLOCK.md) time and each first
estimate against the mean of the second and third worker times. No
elapsed time is assigned to a timeout.

For each case or time ratio use the larger of observation / reference
and its reciprocal. Count a hit only within 1.30× on **both** CPUs.
Method comparisons keep compiler and stdin fixed. Input comparisons
keep the executable fixed. Build comparisons keep method and stdin
fixed. They compare GCC with Clang or Rust.

| Batch | Reading | Time | Method ratio | Input ratio | Build ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| Transfer | First worker | 197 / 248 | 80 / 124 | 224 / 388 | 73 / 124 |
| Transfer | Direct C timer | 112 / 248 | 78 / 124 | 187 / 388 | 73 / 124 |
| Transfer | Control | 125 / 248 | 84 / 124 | 254 / 388 | 85 / 124 |
| Transfer | Balanced | 125 / 248 | 84 / 124 | 254 / 388 | 85 / 124 |
| Extension | First worker | 127 / 144 | 59 / 72 | 173 / 228 | 52 / 72 |
| Extension | Direct C timer | 36 / 144 | 44 / 72 | 134 / 228 | 51 / 72 |
| Extension | Control | 62 / 144 | 35 / 72 | 182 / 228 | 39 / 72 |
| Extension | Balanced | 62 / 144 | 35 / 72 | 182 / 228 | 40 / 72 |

For order, restrict the reference to gaps of at least 1.25× on each
CPU with the same winner. Require both observations to choose that
winner. For the 2× column require both references and both observations
to identify the same method as at least twice as slow.

| Batch | Reading | Method order | Input order | Build order | Detected 2× method gap |
| --- | --- | ---: | ---: | ---: | ---: |
| Transfer | First worker | 47 / 50 | 230 / 236 | 10 / 13 | 1 / 2 |
| Transfer | Direct C timer | 49 / 50 | 230 / 236 | 13 / 13 | 0 / 2 |
| Transfer | Control | 50 / 50 | 233 / 236 | 11 / 13 | 0 / 2 |
| Transfer | Balanced | 50 / 50 | 233 / 236 | 11 / 13 | 0 / 2 |
| Extension | First worker | 54 / 54 | 130 / 130 | 48 / 48 | 14 / 19 |
| Extension | Direct C timer | 54 / 54 | 129 / 130 | 48 / 48 | 15 / 19 |
| Extension | Control | 54 / 54 | 129 / 130 | 36 / 48 | 17 / 19 |
| Extension | Balanced | 54 / 54 | 129 / 130 | 36 / 48 | 17 / 19 |

The two meters share the strong method order and the weakness on
extension builds. The 104 method comparisons and the 57 separating
limits have different selection rules. Cases reuse binaries and inputs,
and both CPUs share one host. These counts describe the registered
experiments and cannot establish accuracy on arbitrary submissions.

## Offline replay

From the Durante repository, score the archived registrations and
responses and reproduce the combined bounds.

```sh
python3 -B -m experiments.locality.trial_limits > transfer-limits.json
python3 -B -m experiments.locality.trial_limits --extension > extension-limits.json
python3 -B -m experiments.locality.trial_worker > transfer-worker.json
python3 -B -m experiments.locality.trial_worker --extension > extension-worker.json
python3 -B -m unittest experiments.locality.test_trial_limits experiments.locality.test_trial_worker
python3 -B - <<'PY'
import json
from pathlib import Path
from experiments.locality import device_votes

rows = []
for batch in ("transfer", "extension"):
    result = json.loads(Path(f"{batch}-limits.json").read_text())
    rows.extend(result["plus"]["winner_cases"])
for direction in ("forward", "reverse"):
    print(direction, device_votes.scale_ceiling(rows, direction))
PY
```
