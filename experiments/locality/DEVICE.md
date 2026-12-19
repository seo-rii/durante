# Does one ordinary run behave like a CPU?

## Protocol

This study complements the [Milan CPU and deadline checks](README.md).
The primary questions concern **ratios** at a fixed clock.

* For identical stdin, which solution runs faster? How costly would it be
  to select the solution that looks faster on Durante?
* How does CPU time grow from one input size to the next?
* At a fixed size, how much does a change of input distribution matter?

Use the existing v15 worker client, GCE Milan prices and default dispatch.
No new observation selects a price, a sampler setting or a scale. Read the
**first** completed ordinary run in each schedule. All three estimates
per schedule count for repeatability. Keep both schedules and all eight
problems, including short and ambiguous results. There is no retry or
best-of-three selection of successful estimates.

### Design

Each of the eight new tasks has two implementations in the same language,
four sizes, two input distributions and two seeds (0x6a09e667 and
0xbb67ae85). Generate text before launching either solution. Both read
the exact same bytes, solve the problem and write a single integer. Check
tiny instances against independent Python oracles and require equality of
the two full outputs before registration. The four executables each
implement four tasks. No CPU time, generation seed or distribution flag
is sent to a guest.

Run the registered 256 cases once in each direction on different physical
cores (CPU 1 forward, CPU 3 reverse) of the same EPYC 7B12 VM. Keep ASLR
enabled and CPU normalization, short-case sampling and automatic replay
off. Balance the order of the two programs and keep them adjacent. Each
group of three trials includes two generous native runs and one metered
run, rotating the position of the latter. Use all six generous native CPU
readings to form the median. Compare against three fresh native verdicts
at each of the integer limits around 90% and 110% of that median. Omit
a lower limit of zero. Count split verdicts separately. A timeout never
supplies an elapsed-time label. This is the same crossover protocol as
the [earlier solver matrix](solver_matrix.py).

### Comparisons chosen before timing

Report the 128 algorithm, 192 adjacent-size and 128 distribution
contrasts separately. The two schedules are repeats of the same cases.
They are not two independent populations. Each problem contributes the
same number of contrasts. Show all ratios as second / first and measure
the discrepancy by the larger of observed / predicted and predicted /
observed. Use unrounded cross-products for ordering and thresholds.
Report the median, nearest-rank 95th percentile, worst discrepancy, and
shares within factors 1.10, 1.25, 1.30, 1.50 and 2.00. Compare with the
other core's native ratio and simple instructions plus REP bytes.

A stable contrast requires disjoint native ranges on **each** core in
the same direction. Show a second subset with at least a 25% difference
of native medians on both cores. Also report the cases at or above 2×.
Count ties as unresolved predictions, never as successes on separated
pairs. Keep disagreements and overlaps in the ratio statistics. For
algorithm choices report the native time of the model's pick divided
by the faster native time, counting a predicted tie conservatively as
the slower pick. Do not infer sample independence from these counts.

For comparison report the original absolute nanoseconds, the existing
single clock factor from 48 earlier inputs, the cost of measuring and
the spread across all six estimates. The factor is a diagnostic for
this host only. It has no effect on the ratio comparisons, worker
policy or default estimator.

### CPU-intensive extension

Use the same design and formulas for four more tasks, with a single new
seed 0x3c6ef372 and the same four levels. Run the 64 cases with GCC 12
and again with Clang 21 using C++20, -O2, static linking, the same source,
and the same inputs. Keep the two builds separate. For each build the
comparisons are 32 algorithm choices, 48 adjacent sizes and 32 changes
of distribution. The 64 compiler comparisons reuse those timings. They
compare Clang / GCC at fixed source, algorithm, problem and input.
Compiler runs are separate schedules. The comparison includes normal
differences in load between schedules.

Report changes in the preferred algorithm between the two distributions.
Require two stable comparisons, one per distribution. A correct switch
requires selecting **both** winners. Also count predictions of a switch
on a pair of distributions that actually favored the same solution.

### Common native deadlines

Test the eight original tasks at the same 2, 4, 8, 16, 32, 64, 128
and 256 ms limits. Each pair receives three fresh native votes for
each solver and limit on CPU 2. Rotate the limits and the order of the
solvers. Keep both directions of the earlier study as sources of
predictions. Use only the selected first estimate per executable and
input for all eight limits. Reuse the six generous native runs per
schedule for a separate median-based comparison with the third core.

Separate out the deadlines where one implementation always passed and
the other always timed out. When checking all 16 inputs of a problem
together, a single unanimous timeout establishes a submission timeout.
A clean finish requires unanimous acceptance on every input. Otherwise
leave the submission undecided. There are 2,048 individual deadlines,
1,024 pairs of individual deadlines and 64 pairs of submission deadlines.
They describe the same 6,144 native trials. Never add these scores.

### Direct controls and matched follow-up

The next checks were designed after seeing the first worker results.
They reuse the original estimates. All direct runs measure user plus
system time from wait4, with stdin from a regular file, ASLR on,
CPU 0 forward and CPU 2 in reverse order. These are different launch
conditions from the worker. All trials check the binary, input and output
digests. Use 16 rounds. Require the same winner in at least 14 paired
rounds on **each** core and also report unanimity. Compare medians
regardless of the vote. Never use the other core's time in a ratio.

For the eight problems, each round consists of 16 problem and seed
blocks, each with 16 executions. Both levels use a Williams design
to balance positions and ordered neighbors within each sequence.
For the CPU-intensive tasks, put the two compilers next to each other
for each problem, size, distribution and implementation. Eight blocks
per round, one per problem and pair of nearby sizes, each have eight
compiler pairs. Use an eight-position Williams design twice. Every
pair appears in every position with each compiler first once.
The middle step in input size compares the two blocks of one problem
in the same round. Those two sizes are in separate blocks.

Sliding medians accounted for all six wrong solution choices in the
first direct study. To test whether that effect survives a change
of data, hold the original GCC executables and the length (192,000)
fixed. Use two new seeds (0xa54ff53a and 0x510e527f). For each, use the
same distinct eight-digit integers both shuffled and sorted, at window
widths 63, 511, 4,095 and 32,767. Keep the length in bytes constant by
padding the width field. Solve all 16 inputs with both algorithms.
Compare adjacent widths, orders of the same values, and the two solvers
on the same stdin. Apply the same worker schedules and direct protocol,
with two seed blocks per round. This is a targeted check of sensitivity
to the data and window, separate from the original eight problems.

### Four Rust tasks that exercise memory

Use the same 4 × 2 × 2 design as the longer C++ programs with another
seed (0x9b05688c), GNU/Linux Rust 2024 and rustc -O. The two new binaries
each implement all four problems. The earlier Milan programs also
include sieving and matrix multiplication. These are new sources and
inputs. They do not establish four entirely new algorithm families.

* Count primes from 1 to n or from n+1 to 2n, with n up to 20 million.
  Compare a full table with a segmented sieve in 32 KiB blocks.
* Multiply two square matrices of decimal digits with side lengths
  128 to 512. Compare column reads with a one-time transpose. Change
  the second matrix to its diagonal while retaining all n cubed products.
* Follow a single directed cycle for exactly 128 steps from every
  start. Compare completing each walk with advancing all walks one
  step at a time. Relabel the same cycle without changing the byte
  length of the input, number of edges or number of steps.
* Find the longest common subsequence of two strings with length up to
  5,184. Use two or 26 distinct symbols. Evaluate the same recurrence
  in a full table or two rolling rows.

Check 40 small inputs against simple oracles for both implementations.
Independently check all 32 larger answers by counting primes at integer
quotients, multiplying integer matrices with NumPy, mapping positions
on the cycle and computing a bit-parallel LCS. Use one direct block
per task. Each block occupies each position in four of the 16 rounds.

### How good is one native measurement?

For a post-hoc comparison set aside the **first** generous native
reading for each program on each core. Use the later five worker
or fifteen direct readings to calculate each reference median.
Compare that CPU's first reading and the first ordinary estimate
against the same reference. Within each pair take the ratio B / A.
Count an order only if the two reference ratios are on the same side
of 1. A correct order requires both first readings (or both estimates)
to get the sign right. The clearer subset requires at least a 25%
gap on each reference. Keep ties and conflicting orders in the ratio
and selection cost distributions. Use the larger of the two errors
per pair. This comparison favors the native reading because it runs
on the same core as its reference.

### A fresh CPU voting at the same deadlines

After scoring CPU 2, repeat the 6,144 native tests on CPU 0. Use the
same packets, limits and balanced order. Each method goes first 24 times
per problem and limit. For every input, method and limit, compare the
first **actual verdict** on each CPU with one ordinary prediction.
With binary verdicts, either all three agree or just one differs.
Keep each prediction schedule separate. Count stable decisions when
all six native votes agree. Report any change across all six estimates.

For a second comparison, set aside the **first** native vote on each
CPU. Where all four remaining votes agree, compare their decision
with each held-out vote and each first prediction. This reference is
conditional on agreement. It favors stable environments and shares a
CPU with the held-out native votes. Keep splits visible. Separately
report cases where the two solutions have opposite six-vote decisions.
These tests use the same inputs as the CPU 2 study. Count each input,
solver and limit once per comparison, regardless of execution count.

Using the four reference votes, also find the highest unanimously
timed-out limit and lowest unanimously accepted limit per executable
and stdin. Score both decisions together. Retain separate counts
for one-sided, missing and crossed limits. Missing an upper bound
can mean that the four votes split at 256 ms.

Finally, extend both complete schedules to the other 224 pairs of
executable and input. Keep the same limits and voting protocol.
Run GCC then Clang on CPU 2 and reverse the order on CPU 0.
The window study and the four Rust tasks each use CPU 2 then CPU 0.
There are 23,040 fresh native worker executions under fixed limits
in all. The 14,400 crossover executions include 2,880 ordinary
measurements. A further 15,360 direct native launches bring the
total to 52,800. The counts below
describe overlapping aspects of those executions.

## Reading the results

Run from the Durante checkout with Python 3.11+ and NumPy. Replay
reads the pinned archives and runs no guest code. The optional standalone
[Korean viewer](device_view.html) needs a new output path. Select a
comparison to see its measurements, individual prices and the actual
worker votes at any of the eight common deadlines for all five groups.

```sh
OPENBLAS_NUM_THREADS=1 python3 -B -m experiments.locality.device_study --brief --html comparison.html
OPENBLAS_NUM_THREADS=1 python3 -B -m experiments.locality.device_study > comparison.json
```

The ten executable files and 208 distinct inputs give 480 different
executable and input pairs. The window cases reuse both C++ binaries
from the first study. The compiler cases reuse all 32 of the longer
inputs. There are 2,880 complete ordinary reports across the two
schedules. Recomputing each one with the public report decoder and
adding all 22 charges reproduces the corresponding crossover estimate.
The final conversion rounds up to a whole nanosecond, once. An estimate
exactly at the limit passes.

| Inputs | Method A | Method B | What changes at a fixed size |
| --- | --- | --- | --- |
| C++ range distinct counts | Fenwick tree | Mo's algorithm | random vs short intervals |
| C++ lowest common ancestors | binary lifting | Euler tour and range minimum | random tree vs path |
| C++ string matches | KMP | Z algorithm | random vs repetitive text |
| C++ sliding median | two multisets | compressed Fenwick tree | random vs staircase values |
| Rust jump costs | monotone deque | heap | nonnegative costs vs runs of discounts |
| Rust interval overlap | difference array | sorted events | scattered vs aligned bookings |
| Rust zero-sum subarrays | prefix hash map | sorted prefix sums | random walk vs cancelling pairs |
| Rust DAG reachability | bitsets | breadth-first search | general vs depth-one DAG |
| C++ knapsack | weight DP | value DP | exchange the weights and values |
| C++ pairs within a radius | all pairs | sweep by x | rotate the same cloud of points |
| C++ shortest paths | Floyd–Warshall | repeated Dijkstra | sparse vs dense graphs |
| C++ convolution | schoolbook | Karatsuba | dense vs sparse signal |
| Rust prime counts | full sieve | segmented sieve | position of a fixed-width interval |
| Rust matrix product | column reads | transpose first | dense vs diagonal right matrix |
| Rust cycle walk | one start at a time | all starts per step | relabel the same directed cycle |
| Rust LCS length | full table | two rows | change the alphabet |

### Relative times on the Aonohako worker

These are EPYC 7B12 observations. A ratio is time B divided by time A.
Divide the larger of the two ratios (predicted and native) by the smaller
to get a symmetric error factor. For example, predicting a 2× slowdown
when the actual slowdown is 1.6× gives a factor of 1.25. Retain the
**worse** error of the two schedules, even on overlapping or conflicting
native ranges. The first three columns of counts below require the first
estimate in **each** direction to get the order right.

| Comparison | Stable | Stable, ≥1.25× | Stable, ≥2× | Factor ≤1.30, all |
| --- | ---: | ---: | ---: | ---: |
| Eight tasks, solutions | 77/80 | 71/73 | 14/14 | 85/128 |
| Eight tasks, size | 145/145 | 132/132 | 24/24 | 79/192 |
| Eight tasks, distribution | 42/48 | 40/44 | 17/17 | 46/128 |
| Longer GCC, solutions | 28/30 | 28/28 | 17/17 | 19/32 |
| Longer GCC, size | 30/30 | 18/18 | — | 33/48 |
| Longer GCC, distribution | 24/24 | 22/22 | 20/20 | 21/32 |
| Longer Clang, solutions | 31/31 | 31/31 | 16/16 | 10/32 |
| Longer Clang, size | 28/28 | 17/17 | — | 37/48 |
| Longer Clang, distribution | 24/24 | 22/22 | 18/18 | 22/32 |
| Same source, Clang / GCC | 35/48 | 32/32 | 22/22 | 35/64 |
| Follow-up, solutions | 9/12 | 8/10 | — | 9/16 |
| Follow-up, window width | 10/10 | 6/6 | — | 21/24 |
| Follow-up, order of the same values | 8/16 | 8/14 | — | 5/16 |
| Rust memory tasks, solutions | 24/24 | 24/24 | 14/14 | 5/32 |
| Rust memory tasks, size | 44/44 | 43/43 | 18/18 | 24/48 |
| Rust memory tasks, distribution | 8/11 | 8/10 | 6/6 | 5/32 |

The model captured all eight changes of preferred algorithm among 14
stable distribution comparisons in the longer GCC tests. It predicted
two extra switches. For Clang it captured all seven changes among 15,
with no extra switches. Even with the correct winner on all 31 stable
Clang pairs, the median error factor over 32 speed ratios was 1.44.
Cross-compiler results include the effect of running the builds in
separate schedules.

### Absolute times, cost and deadlines near the native median

The unit is **Milan CPU time**. Native clock rates, host load, process
startup and I/O costs can differ. This local VM has no new Milan votes.
Each cell below gives the CPU 1 and CPU 3 results, in that order.
Overhead divides sums of per-case medians of metered and generous
native runs. HTTP includes the request and response. Execution time
of the instrumented guest never supplies a feature to the model.

| Cases per CPU | Timing within ±30% | Correct unanimous verdicts | Missed TLE | False TLE | Metered/native CPU | HTTP |
| --- | --- | --- | --- | --- | --- | --- |
| Eight tasks, 256 | 199, 206 | 332/452, 335/428 | 105, 69 | 15, 24 | 6.17×, 5.98× | 1.70×, 1.68× |
| Longer GCC, 64 | 48, 47 | 67/120, 55/111 | 43, 49 | 10, 7 | 2.69×, 2.72× | 2.17×, 2.20× |
| Longer Clang, 64 | 35, 31 | 66/117, 66/114 | 37, 36 | 14, 12 | 2.56×, 2.58× | 1.95×, 2.00× |
| Matched windows, 32 | 25, 24 | 43/57, 38/53 | 3, 4 | 11, 11 | 4.06×, 4.02× | 2.16×, 2.16× |
| Rust memory tasks, 64 | 26, 25 | 59/95, 54/96 | 27, 31 | 9, 11 | 3.61×, 3.44× | 1.75×, 1.76× |

Across the 256 original cases, the median range of the six estimates
divided by their median was 0.118%. The corresponding median spread
between the two native medians was 26.50%. Of the 880 unanimous
schedule-specific deadlines, the six estimates crossed one. Rust
`zerosum/180000/0/0/sort` ranged from 10,989,362 to 11,001,008 ns
on an 11 ms native timeout. None crossed a unanimous near-median
deadline in the other four panels. A narrow estimate range by itself
says nothing about bias.

### One reading against later CPU timings

Across the five groups, 169/177 stable solution choices agreed with
both first worker estimates. Of the direct comparisons with at least
14 of 16 paired wins in the same direction on both cores, 193/204
agreed with both estimates. Each denominator counts a given build pair
and input once. A popular workload or a different choice of inputs can give
different pooled results.

The stability criteria remove many close calls. The following table
instead requires only that the **later medians** agree on which side of
one the ratio lies, as specified above. The last two columns retain
every comparison, including the ambiguous ones. A factor of 1.30 means
the interval from 1/1.30 to 1.30 times the reference.

| Comparison | First CPU order | Durante order | First CPU ratio within 1.30 | Durante ratio within 1.30 |
| --- | ---: | ---: | ---: | ---: |
| Solutions, worker | 203/218 | 201/218 | 195/240 | 120/240 |
| Solutions, direct | 222/234 | 214/234 | 229/240 | 145/240 |
| Adjacent sizes or window widths, direct | 344/357 | 352/357 | 339/360 | 349/360 |
| Distributions, direct | 187/221 | 168/221 | 229/240 | 196/240 |

For a twofold slowdown, the first direct CPU timings found 64/65 and
Durante found 61/65. Both first readings had to reach the threshold
in the right direction. On the 168 pairs below it, both readings stayed
below it in 163 and 149 pairs respectively. The remaining seven had
conflicting references. All four missed slowdowns were cycle walks.
At a fourfold slowdown, the corresponding hits dropped to 23/24 and
10/24. See the [dependent-load study](GUARD.md) for a concrete cause
and separate experimental clients.

### What one fixed deadline separates

No prediction changed across the six reports at any of the 3,840
common decisions. On the 3,641 where all six CPU votes agreed, each
first prediction matched 3,522. There were 107 missed and 12 false
timeouts. The model got both calls right on 84/132 deadlines with
one unanimous winner and one unanimous timeout. A deadline that is
easy for both programs or impossible for both is a weaker test.

Use four reference votes to compare each first prediction and each
first actual verdict on the **same** decisions. The two first predictions
had identical counts in all rows. The two CPU columns refer to cores of
one machine.

| Agreed cases | CPU 2 | CPU 0 | Durante |
| --- | ---: | ---: | ---: |
| All agreed limits | 3,659/3,676 | 3,652/3,676 | 3,551/3,676 |
| Both ends of the accepted and timed-out bracket | 434/450 | 427/450 | 345/450 |
| Exactly one solution passed, both calls correct | 141/151 | 137/151 | 98/151 |
| Every separating limit correct for a build and input | 100/110 | 96/110 | 61/110 |

Thirty executable and input pairs had only agreed timeouts. These
have no two-sided bracket. Of the 110 solution pairs with a separating
limit, 32 had more than one. On the 53 missed separations Durante
passed both solutions 47 times and timed out both six times.

Even with all labels available in advance, [the exact upper bounds](monotone_bounds.py)
on correctly separated deadlines were 102/151 with one clock multiplier
and 120/151 with any nondecreasing mapping of the estimate. Instructions
plus REP bytes had corresponding bounds of 100/151 and 117/151.
These are limits on transforming one observed score for these programs.
They impose no such limits on a new measurement that can change the
order or on another processor.

### Why the predicted order can be wrong

For the matched window study the sorted sequence ran faster than the
shuffled sequence in all eight multiset comparisons on both worker
CPUs. Durante predicted the opposite eight times. The Fenwick solver
had the right order in all eight. With width 32,767 and the first seed,
sorting reduced the CPU 1 median from 88.178 to 58.976 ms for the
multiset implementation, while the first prediction increased from
54.398 to 64.485 ms. Its instruction count increased by 54,478,670.
The largest increase, 10.725 ms, came from the `pressure_x128` charge
including load delay. These are arithmetic contributions to the
prediction. No hardware counter measured a 10.725 ms stall.

[device_controls.py](device_controls.py) also verifies two finite
counterexamples to repricing. In each contrast label the slower
case S and the faster case F by native time. For each of the 22
priced quantities take the **maximum** observed for S over all six
measurements and the **minimum** observed for F. Sum the differences
with the stated positive multiplicities. Every column is nonpositive.
For any one nonnegative price vector, at least one predicted S must
therefore cost no more than its F. A monotone final conversion cannot
recover all the strict orders.

* `WITNESS` uses four copies of one jump-cost contrast and one
  KMP contrast. The worker ranges do not overlap and both median
  differences exceed 25% on each worker core. Jump costs were within
  4% on both direct cores, so the size of this difference depends on
  how the program was run.
* `DIRECT_WITNESS` uses one Z vs KMP comparison, one tree shape
  comparison and two sliding median comparisons. Each direct core
  agrees in at least 14 of 16 rounds with a median gap of at least 20%.
  Both worker medians also agree in direction, with some overlapping
  ranges. Even using the extreme counts above, the total instruction
  difference is −39,466 and the pressure difference is −3,955,811.

These contrasts were found after examining the data. They establish
an obstruction for the current price terms. They give no frequency
estimate for future problems.

### What varies between real CPUs?

[device_peers.py](device_peers.py) revisits two earlier registrations.
It uses the same executable and stdin on both devices, matches the
boundary used to launch the program, and compares ratios. These
historical observations are separate from this study's local trials.

* On 40 long examples measured on Milan and Sapphire Rapids, 100 of
  114 within-executable pairs had disjoint ranges in the same direction.
  Durante ordered all 100 correctly. The 95th percentile error factor
  relative to Intel was 1.059 for Durante and 1.050 for Milan. The
  Milan observations contributed to fitting these prices.
* On 187 earlier examples there are 140 comparisons between different
  solvers for identical stdin, including 90 from one problem. Milan
  and the local EPYC agreed on 106 disjoint orders, disagreed on one,
  and left 33 unresolved. Durante matched the 106, including 91/91
  after excluding calibration inputs and sources shared with training.
  Error factors relative to the local CPU at the 95th percentile were
  1.50 for Durante and 1.67 for Milan.
* On the same pairs, using two Milan boots instead gave 112/118 correct
  stable orders. The VM comparisons select different sets of stable
  examples. This limits how much can be inferred from a perfect count.

## Reproducing a capture

Use the local [v15 worker setup](README.md#replaying-the-registered-requests-through-the-worker).
The pinned machine ran Linux 6.1.0-58-cloud-amd64. The C++ compilers were
GCC 12.2.0 and Clang 21.0.0, Rust was 1.94.0, and the worker built with
Go 1.26.11. All source, executable, input, oracle, request, worker,
image and client hashes must match. A different compiler may change
the ELF even with the same flags. Use a fresh private directory.
The example uses Bash from the Durante root. Set `AONOHAKO`, `INSTALL`
and `IMAGE` to the matching local checkout, installation and image.

```bash
set -euo pipefail
umask 077
export CGO_ENABLED=0 OPENBLAS_NUM_THREADS=1
out=$(mktemp -d)

# Build and check the original data and both orders.
for group in device device-long device-clang device-window device-memory; do
    flags=()
    if [[ $group != device ]]; then flags=("--${group#device-}"); fi
    for order in forward reverse; do
        direction=()
        if [[ $order == reverse ]]; then direction=(--reverse); fi
        python3 -B -m experiments.locality.device "${flags[@]}" "${direction[@]}" \
            --prepare "$out/$group-$order.jsonl.gz"
    done
done

run_worker() {
    local group=$1 order=$2 cpu=$3
    bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$cpu" \
        "$out/$group-$order" "--$group" "$out/$group-$order.jsonl.gz"
}
run_worker device forward 1
run_worker device reverse 3
run_worker device-long forward 1
run_worker device-clang reverse 3
run_worker device-clang forward 1
run_worker device-long reverse 3
run_worker device-window forward 1
run_worker device-window reverse 3
run_worker device-memory forward 1
run_worker device-memory reverse 3

# Each of the following captures supplies new native votes. Its score
# uses the installed predictions, preserving a reference across captures.
run_limits() {
    local group=$1 cpu=$2
    bash experiments/locality/capture_long.sh "$AONOHAKO" "$INSTALL" "$IMAGE" "$cpu" \
        "$out/limits$group-$cpu" "--device-limits$group" "$out/device$group-forward.jsonl.gz"
}
run_limits "" 2
run_limits "" 0
run_limits -long 2
run_limits -clang 2
run_limits -clang 0
run_limits -long 0
run_limits -window 2
run_limits -window 0
run_limits -memory 2
run_limits -memory 0
for group in standard compilers window memory; do
    for cpu in 0 2; do
        flags=()
        if [[ $group != standard ]]; then flags=("--$group"); fi
        python3 -B -m experiments.locality.device_native "${flags[@]}" \
            --capture --cpu "$cpu" --archive "$out/direct-$group-$cpu.json.gz"
    done
done
```

The archive installed in this checkout is immutable for offline
scoring. Use the original request stream when inspecting a new capture,
for example

```sh
python3 -B -m experiments.locality.device_replay --long \
    --archive "$out/device-long-forward/device-replay.json.gz" \
    --requests "$out/device-long-forward.jsonl.gz"
```

Individual `.json.gz` files preserve timings and outcome evidence,
including split votes. Replaying them does not compile or execute the
submitted binaries. The two native-only controls and the crossover
require different request bodies. Only identical immutable request bytes
and their hashes are reused within a group. Every trial executes and
checks its own response. A paired preparation benchmark on 64 real
requests, four repetitions per implementation, reduced the sum of
per-request median CPU times from 7.56 s to 3.11 s. This measures
encoding and hashing the 15 crossover requests per case. It excludes
HTTP, worker and guest execution.
