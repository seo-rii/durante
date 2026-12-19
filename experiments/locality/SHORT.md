# Measuring short loops with dispersed writes

The new client corrected the last inverted Rust comparison in the
[Indexed study](INDEXED.md). On the original worker records it got
all 60 clear method orders right and missed two fewer timeouts on
each CPU. Measurements taken later show why this result alone cannot
justify replacing native judging.

## What the client measures

In the [Rust histogram](colors.rs), eight instructions generate a
key and check its bounds. A separate block increments a table word,
decrements a register and branches back. A short run can finish with
only a few ordinary samples on those last three instructions.

The Short build in `experiment/v15-guard-20261217` follows the
successor of a sampled register-only guard or starts at a sampled
indexed write. It checks the loop period on the next trip. Later
observations are 16–47 trips apart. The client counts a step only if
it reaches the same update at the expected instruction position with
the same base and address description. It follows at most four sites
per thread and takes at most 256 observations at each. It leaves the
ordinary sampling schedule, prices and [worker clock](STARTUP.md)
unchanged.

The observed span and repeated page hits bound the candidate page
count P. For the N confirmed iterations the estimate is
`P × (1 − (1 − 1/P)^N)`, rounded to whole pages. For example, drawing
4,096 times from 4,096 equally likely pages gives 2,589 distinct
pages in expectation. The ordinary history takes precedence once it
has 16 visits. Both paths suppress previously cleared pages and
share the same limit on total delay. Skewed or periodic access can
violate the uniformity assumption. Early loop exits and the initial
wait for a sample can also leave some work unobserved.

## Same ten problems and original worker times

Both clients ran against the same inputs on CPUs 0 and 2. Each of 196
executable/input combinations had eight native launches and two per
client on each CPU, for 4,704 direct launches. We reused 9,408 worker
votes. The first run on each CPU stays out of the reference. The
two later votes on each CPU must all agree at each limit. This leaves
1,501 of 1,568 decisions. A sole finisher requires exactly one accepted
method with both decisions settled.

The timing reference is the mean of the two later worker times per
CPU at 256 ms. Timing and method ratio hits require both CPUs within
a factor of 1.30. A clear order requires the same winner and a gap
of at least 1.25× on both CPUs. These are selected memory workloads
used during development. No new fit or per-problem setting was used.
Pairs of numbers give CPU 0 / CPU 2.

| Clock | Times / 196 | Ratios / 98 | Decisions / 1,501 | Missed timeouts | False timeouts | Sole finisher / 102 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First native | 183 | 87 | 1,496 / 1,497 | 2 / 3 | 3 / 1 | 100 / 101 |
| Indexed | 62 | 69 | 1,434 | 66 | 1 | 84 |
| Short | 62 | 70 | 1,437 / 1,438 | 63 / 62 | 1 | 86 |
| Indexed projected | 131 | 64 | 1,463 | 17 | 21 | 76 |
| Short projected | 132 | 65 | 1,465 | 15 | 21 | 78 |

The two additional projected matches were in the 48 density cases.
The totals for access, transfers and arrays stayed the same. On the
4,096-card input, projected histogram time rose from 2.333 / 2.313 ms
to 10.595 / 10.699 ms. The original worker took 12.088 / 11.193 ms.
The merge projected to 2.439 / 2.451 ms and took 2.598 / 2.477 ms.
This brought correct clear orders from 59 to 60 of 60. The measured
code still uses a single launch for each estimate.

## Repeatability and cost

We separately alternated the clients on CPU 4 over 24 pairs with
ASLR enabled. Indexed projected 2.294–2.340 ms for that input.
Short projected 10.392–10.848 ms. All 24 Short readings exceeded
8 ms. The [earlier burst experiment](INDEXED.md) crossed that limit
in only 16 of 24 runs.

Across the 196 combinations we compared all four readings from
the two CPUs and two passes per client. Exact agreement changed from
106 to 105, agreement within 1% from 171 to 175 and the worst ratio
from 1.04171 to 1.02164. Instrumented CPU time over both passes
grew by 0.27%, from 56.359 to 56.512 seconds, or 6.33× and 6.35×
the native reference. The first pass grew from 28.496 to 28.693
seconds. This experiment does not demonstrate a speedup.

The 384 [assembly launches](PAGE_MARKS.md) preserved the estimates
for all 16 unguarded controls. In the separate guarded assembly
test, both alignments of 4,096 updates touched 2,611 pages. Delay
rose from zero to 117,119 and 117,810 `load_delay_x4` units respectively
with 60 ordinary observations in each run. A 128-page ring cost 6,383
units. Dense, two-page and sequential inputs stayed at zero. After a
clearing pass, dense and sparse inputs cost 16,060 and 16,042 units.
Plain and live reports agreed in all 107 sparse controls.

## Repeating the same worker requests

We ran all 2,304 native requests in the density batch again using
the original user programs and the same request hashes, deadline
schedule, worker binary, runtime image, CPU model and kernel. The
two rounds used the same estimates. The report keeps this second
reference under `repeat_density` and leaves the original scores
intact. Host scheduling and memory backing are uncontrolled. These
measurements cannot identify the cause of the timing change.

For Rust inputs with 4,096-byte spacing the native times in ms were
as follows. Times are means of the two later 256 ms runs per CPU.

| Cards per team | Original histogram | Original merge | Repeat histogram | Repeat merge |
| ---: | ---: | ---: | ---: | ---: |
| 4,096 | 12.088 / 11.193 | 2.598 / 2.477 | 4.881 / 4.490 | 2.785 / 2.650 |
| 32,768 | 13.772 / 12.786 | 3.617 / 4.008 | 5.961 / 5.825 | 3.932 / 3.910 |
| 262,144 | 17.675 / 18.370 | 12.315 / 13.455 | 8.990 / 8.807 | 13.645 / 12.604 |

The histogram remained slower at 4,096 cards but became faster
at 262,144. The 4,096-card histogram passed the 8 ms limit on the
repeat. Of 358 decisions settled in both rounds, seven went from
timeout to accepted. A fixed deterministic estimate cannot match
both outcomes on any of those seven inputs at the same limit.

| Worker references for 48 cases | Client | Clear orders | Projected decisions | Missed timeouts | False timeouts | Sole finisher |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Original | Indexed | 18/19 | 360/372 | 11 | 1 | 13/21 |
| Original | Short | 19/19 | 362/372 | 9 | 1 | 15/21 |
| Repeat | Indexed | 12/14 | 359/365 | 4 | 2 | 12/15 |
| Repeat | Short | 13/14 | 359/365 | 3 | 3 | 13/15 |

The 60/60 order result applies to the original ten-problem reference
only. The repeated experiment covers two problems. The Short model
still improves ordering there but trades a missed timeout for a
false timeout. Native confirmation remains necessary.

## Additional seeds

In a separate check we used the same Rust histogram with 4,096 keys,
spacings of 1 and 1,024 words, and seeds 1, 42, `0x12345678` and
`0xdeadbeef`. This is one executable on 32 new inputs. We checked
each answer against [the independent oracle](colors.py). Each client
ran twice on CPU 4. The pinned Aonohako worker ran 1,536 new native
requests on CPUs 0 and 2. We compared each pass separately with the
same later-vote rule. These results stay separate from the ten-problem
comparison and its two-CPU timing criterion.

For the dispersed inputs, these are the medians across seeds in ms.
Each worker value per seed averages the four later 256 ms runs. Each
client uses its first projected time.

| Cards per team | Worker | Indexed | Short |
| ---: | ---: | ---: | ---: |
| 1,024 | 4.415 | 2.239 | 4.732 |
| 2,048 | 5.220 | 2.261 | 7.061 |
| 4,096 | 5.045 | 2.297 | 10.657 |
| 8,192 | 5.375 | 2.372 | 14.002 |

The worker was faster on the dense layout in all 16 pairs. Short
recovered all 16 orders on both passes. Indexed recovered 13 on the
first and 14 on the second. Each Short pass matched 236 of 245
settled decisions, up from 229. Missed timeouts fell from 15 to zero
but false timeouts rose from one to nine. These measurements show
substantial overestimation on larger dispersed inputs.

The [process page experiment](PAGE_POLICY.md) changes only a local
process setting while replaying those same worker requests. It also
measures actual backing and page faults in a separate native control.

## Reproduction

From the Durante root in `feat/v15-locality-20261212`, replay the
archives, check the regression tests and export raw counters. Aonohako's
Go reference matched all 1,696 Python estimates for these captures.

```sh
python3 -B -m experiments.locality.trial_short > short.json
python3 -B -m unittest experiments.locality.test_{trial_short,trial_indexed,trial_run}
python3 -B -m experiments.locality.trial_counters short > short.jsonl
```

For fresh direct measurements use the [registered binaries](TRIAL_RUN.md)
with equal-length absolute client paths. Set `BASE` to Indexed and
`PLUS` to Short. Choose new output paths for every capture.

```sh
for cpu in 0 2
do
  python3 -B -m experiments.locality.trial_short --cpu "$cpu" \
    --capture "fresh-cpu$cpu.json.gz" --drrun "$DR" --base "$BASE" --plus "$PLUS"
done
taskset -c 0,2 python3 -B -m experiments.locality.trial_short --marks \
  --capture fresh-marks.json.gz --drrun "$DR" --base "$BASE" --plus "$PLUS"
```

The separate 24-pair and seed checks above are supplemental local
measurements. The offline replay covers the paired studies, the
assembly controls and both sets of density votes. To run another
native density round with the original local prerequisites, use
the [worker capture script](capture_long.sh) after generating the
same registered packets.

```sh
python3 -B -m experiments.locality.trial_limits --density --prepare fresh-requests.jsonl.gz
for cpu in 0 2
do
  taskset -c "$cpu" bash experiments/locality/capture_long.sh \
    "$AONOHAKO_ROOT" "$DURANTE_INSTALL" "$IMAGE" "$cpu" "worker-$cpu" \
    --density-limits fresh-requests.jsonl.gz
done
```
