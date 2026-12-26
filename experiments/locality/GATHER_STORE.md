# Can a sequential input hide expensive table lookups?

## Plan before measuring permutation placement and maximum sums

The [neighbor deletion example](TESTED_PAIRS.md#deleting-1048576-points)
reads a dense array of positions. Reading a position is cheap. The
access it selects can be several MiB away from the previous one.
GCC uses the result of this lookup to index a store. Follow the first
lookup only if its result, or a copy of that result, determines a
store index in the same loop body.

Compare these two clients with the existing worker clock. Keep
the prices, sampling period and native deadlines unchanged. Use
the same client for all programs without selecting rules by name,
language, data size or problem.

| Direct client | SHA-256 |
| --- | --- |
| [Two loads and a zero test](TESTED_PAIRS.md) | `285aeead239b42d2c4b414be893deb0604cc47ecedab440c3b806be8c5782e66` |
| Also sample the table lookup | `f44e1af621cb3f1f034af423dad899747f6d5998bd901adc026670c0d5a8131b` |

### Development data

The two [registered problems](trial_links_grid.py) informed this
choice. A wait on a new sampled line and page recovered two missed
submission timeouts. Allowing a smaller wait on a new line of a
previously seen page recovered the same two. Both identified the
correct late inputs. Keep the narrower condition. Also exclude a
branch that writes a register and a store that depends only on a
later lookup. Retest the stricter client against both recordings.

Repeat the [nine earlier schedules](trial_saved_update.py) with both
clients and both CPU orders. Report cost on all 2,380 cases, including
the 160 without matching worker data. Resample entire problems
including both CPUs. Score the other 2,220 cases against their
original native votes. Keep these 75 problems separate from the two
recorded on the [target-ready worker](TARGET_READY.md).

### Independent comparison

Use all 64 [new cases](trial_routing_sum.py). The eight executables
and 16 input streams are distinct from all 2,626 prior cases.

* [Permutation placement](rerouting.py) composes two permutations
  in one loop or first builds an inverse. Shuffle within 256-element
  blocks or across the whole array.
* [Maximum subarray](bestsum.py) compares a running sum ending at
  the current element with a scan tracking the least prefix sum.
  Signs vary independently or stay constant for 64 elements at a
  time. Both methods read sequentially.

Keep all four sizes, both distributions and both GCC and Rust
methods, even when the compiler emits no matching loop. On CPUs
1 and 3 use [both direct orders](trial_gather_pairs.py) with four
unmetered controls on each side. On CPUs 0 and 2 use the same
target-ready server for two complete native recordings, with the
ordinary installed measurements between them. Use 2, 4, 8, 16,
32, 64, 128 and 256 ms. Discard the first native vote at each limit
on each CPU. Report those first runs separately as a baseline.

Score each of the four estimates separately against the first,
second and pooled references. A pooled submission timeout needs
eight timeout votes on the same input. A pass needs eight passes
on every input. Report mixed votes, stable misses and false
timeouts, changes on individual runs, the actual inputs responsible
for each peak, time ratios, method order and paired CPU cost.
Neither experimental client has an installation receipt. Native
judging remains authoritative.

## Results

Sampling the lookup recovered two missed submission timeouts on
neighbor deletion in both recordings. It changed no settled decision
on the independent problems. These measurements give no evidence
of a benefit on a new problem.

Each group has 64 submission limits and 512 input limits. The
development group reuses the [neighbor and square recordings](TESTED_PAIRS.md).
The independent group covers permutation placement and maximum sums.
Each group has 6,144 native launches and 256 installed reports using
`wait_rusage` on the [target-ready worker](TARGET_READY.md).

Settled counts exclude mixed native votes. Errors count decisions
wrong on all four runs, in installed / two-load / lookup order.
Native errors use the excluded first runs on CPUs 0 / 2. Each direct
client agreed with itself on every settled decision. Neither produced
a false submission timeout.

| Group | Recording | Settled submissions | Submission errors | Native errors | Settled inputs | Input errors | Native errors |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | First | 61 | 4 / 4 / 2 | 1 / 1 | 487 | 9 / 14 / 11 | 3 / 2 |
| Development | Repeat | 63 | 6 / 6 / 4 | 1 / 0 | 499 | 14 / 17 / 15 | 4 / 5 |
| Development | Pooled | 61 | 4 / 4 / 2 | 1 / 1 | 483 | 8 / 11 / 9 | 2 / 2 |
| Independent | First | 62 | 2 / 1 / 1 | 2 / 1 | 492 | 10 / 8 / 8 | 9 / 5 |
| Independent | Repeat | 61 | 2 / 1 / 1 | 0 / 0 | 488 | 6 / 5 / 5 | 1 / 0 |
| Independent | Pooled | 60 | 1 / 0 / 0 | 0 / 0 | 477 | 5 / 3 / 3 | 1 / 3 |

Pooling excluded 3 submissions and 29 inputs on development, and
4 submissions and 35 inputs on the independent group. One additional
settled development input varied across the four installed runs.

### Which inputs changed the verdict?

At 16 ms both GCC deletion programs switched their estimated peak
from local to random order at 1,048,576 points. Each random input
timed out on all eight native votes. Times below are in milliseconds.
Native columns average four held runs per recording.

| Random input | First native | Repeat native | Two loads | Lookup |
| --- | ---: | ---: | ---: | ---: |
| GCC columns | 36.78 | 39.64 | 11.283 | 23.622 |
| GCC records | 30.03 | 36.82 | 10.868 | 30.223–30.376 |

On every run, confirmed late inputs accounted for 33 of 35 pooled
submission timeouts, up from 31. GCC records at 32 ms and Rust
columns at 16 ms still escaped detection. The lookup client missed
eight pooled input timeouts and falsely reported one. Both the
[page](probe/gather-page.patch) and [line](probe/gather-line.patch)
pilots made the same two submission corrections and had nine pooled
input errors. The only other change with the final client was GCC
columns at `4096/random`. All four estimates rose from 1.994161 to
2.000023 ms, correcting the first recording. Repeat votes were mixed.
Rust columns peaked at `1048576/random`, Rust records at
`1048576/local` and every square counter at `2048/bits`.

Both direct clients identified confirmed late inputs for all 36
pooled independent submission timeouts. The two-load client already
caught the installed client's 16 ms miss on GCC fused placement.
Both predicted 21.81–21.84 ms on `1048576/random`, which timed out
on all eight votes. All four 32 ms placement verdicts
were mixed when pooled. Each recording alone exposed a missed fused
timeout at that limit, GCC first and Rust on repeat.

Both clients missed two pooled placement input timeouts and falsely
reported one on maximum sums. Only Rust inverse at `65536/local`
changed a decision. The first estimate on each CPU crossed 4 ms
from below, and both other estimates stayed above it. Both recordings
had mixed votes there. Placement peaked at `1048576/random` except
for Rust inverse at `1048576/local`. All sum scans peaked at
`4194304/mixed`.

The lookup matched both 12-instruction GCC deletion loops. Rust
bounds checks split those accesses across blocks. None of the four
placement kernels had the matching descriptor. [GCC](rerouting.cpp)
uses an indexed stream in the fused loop where the rule requires
a base alone, and separates inverse construction into another loop.
The [Rust](rerouting.rs) accesses span multiple blocks.

### Timing and cost

Each pair shows two loads followed by lookup. The factor takes the
larger of estimated over observed time and its reciprocal, using the
worse first estimate across CPUs against the first recording's mean.
CPU seconds cover all 256 metered launches per client per group.

| Group | Factor ≤ 1.30 (of 64) | Median factor | 95th percentile | Worst | CPU seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 39 → 42 | 1.234 → 1.219 | 2.193 → 1.714 | 3.259 → 2.758 | 23.632 → 23.999 |
| Independent | 45 → 45 | 1.177 → 1.174 | 1.548 → 1.546 | 1.959 → 1.959 | 25.179 → 24.675 |

All clients ordered all eight qualifying method pairs correctly.
Only square counting reached a native speed ratio of at least 1.25
on both CPUs, in eight of 32 development pairs and zero of 32
independent pairs. Paired CPU cost rose 1.55% on development and
fell 2.00% on the independent group. There is no consistent speedup.

### Reproduce both comparisons

Replay the archives from the Durante root with fresh output paths.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_gather_pilots \
  experiments.locality.test_trial_gather_pairs experiments.locality.test_trial_gather_results
python3 -B -m experiments.locality.trial_gather_pilots > gather-pilots.json
for group in links-grid routing-sum
do
  python3 -B -m experiments.locality.trial_links_results --gather "$group" > "$group-lookup.json"
done
```

For fresh worker runs follow the [capture commands](TESTED_PAIRS.md#reproduce-the-independent-comparison),
substituting `routing-sum` for `links-grid` for the independent group.
Use equal-length resolved paths for the two clients above.

```sh
for group in links-grid routing-sum
do
  for cpu in 1 3
  do
    taskset -c "$cpu" python3 -B -m experiments.locality.trial_gather_pairs \
      --cohort "$group" --cpu "$cpu" --drrun "$DRRUN" --base "$TESTED" --plus "$LOOKUP" \
      --capture "gather-store-$group-cpu$cpu.json.gz"
  done
done
```
