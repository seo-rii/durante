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
