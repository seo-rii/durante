# Does the load feeding a zero test explain missed timeouts?

## Plan before timing neighbor deletion and square counting

The [first two-read experiment](TESTED_READS.md) could recover one
array address after a register was overwritten. Some loops lose both
the first base and a common index. Others test a field in a record
already sampled at entry. Save both registers where necessary and
keep the ordinary address observation. Track the line and page of
the operand feeding the branch, with one wait shared with the
existing pair charge. Keep the worker model, rates and sample clock
fixed across problems.

| Direct client | SHA-256 |
| --- | --- |
| [Saved register](SAVED_UPDATES.md) | `8b9f175d19bfcdee58f01142322e019583ce80ba358c7208483353fb9d829646` |
| Two loads and a zero test | `285aeead239b42d2c4b414be893deb0604cc47ecedab440c3b806be8c5782e66` |

### Development data

The two [return interval and subset sum problems](SAVED_UPDATES.md)
informed the choice of signal. Compare a wait on a change of
successor with a wait on either a change or a new page. The latter
identified more of the same inputs that timed out in both native
recordings. Keep all pilot runs separate from the main comparison.

Rerun all nine earlier [direct schedules](trial_saved_update.py)
with both clients on CPUs 1 and 3. Report cost on 2,380 cases and
accuracy on the 2,220 cases matched to worker results. Retain all
75 problems, the selected limits, both recordings where available
and every regression. Keep these references on their original
worker build. Compare CPU costs within the same run and resample
whole problems with both CPUs and all repetitions together.

### Independent comparison

* [Neighbor deletion](unlinking.py) removes points from a linked
  list in a random or locally shuffled order. Each removal reads
  both neighbors. Compare records with separate arrays.
* [Square counting](solidtiles.py) counts square submatrices of
  ones with a rolling row or an entire table. The grid contains
  independent bits or runs of up to 32 identical bits per draw.

Keep every [registered case](trial_links_grid.py), including code
with no matching branch. Both problems have two compilers, two
methods, four sizes and two input distributions. The eight
executables and sixteen input streams are distinct from all 2,562
earlier registrations. Use the [same direct order](trial_tested_pairs.py)
as for return intervals. Run both orders on each CPU and retain
all four estimates separately.

Use the [target-ready server](TARGET_READY.md) on CPUs 0 and 2
for both the reference and the installed v15r1 measurements.
Record all 64 inputs at 2, 4, 8, 16, 32, 64, 128 and 256 ms.
Run the native grid once, record the normal measurements in
both orders and repeat the full native grid. Exclude the first
native run at each limit on each CPU from voting. Score each
recording and both together. A pooled timeout requires eight
timeouts on the same input. A pooled pass requires eight passes
on every input. Keep mixed references separate.

Report submission and input errors, which predicted timeouts
hit a confirmed late input, time ratios, method order and CPU
cost. Use one measurement per estimate. Keep the two new problems
separate from the 75 earlier ones. The native worker remains the
judge. Neither direct client has an installation receipt.
