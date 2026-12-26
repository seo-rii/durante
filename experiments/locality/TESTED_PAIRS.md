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

## Independent results

**Keep native judging enabled.** The installed client and both
experimental clients missed the same four submission timeouts
out of 61 settled limits. All four errors were on neighbor
deletion. A single native baseline on either CPU missed one of
the 61. The deadline grids include easy limits well away from the
decision boundary. The error fraction here describes these two
problems and eight deadlines only.

| Native reference | Settled submissions | Stable errors on each client | Settled input limits | Installed errors | Saved register errors | Two-load errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First | 61 | 4 | 487 | 9 | 14 | 14 |
| Repeat | 63 | 6 | 499 | 14 | 17 | 17 |
| Both | 61 | 4 | 483 | 8 | 11 | 11 |

An error here requires four wrong predictions. On the pooled
input limits one additional installed decision varied across
passes. The eight stable installed errors were seven missed
timeouts and one false timeout. Each direct client missed ten
and reported one false timeout. On the 35 pooled submission
timeouts, all clients identified a confirmed late input in 31.
There were no correct peaks caused solely by mixed or passing
inputs.

The missed limits were 16 ms on GCC columns, 16 and 32 ms on
GCC records, and 16 ms on Rust columns. The other three 32 ms
limits on this problem had mixed native votes. The two-load
client recognized a load that feeds a test for zero. This loop
uses loaded values as positions for further reads and writes.
GCC emits one loop body and Rust splits the accesses across
bounds checks.

### Deleting 1,048,576 points

Times in milliseconds are the means of four held native runs
in each recording and four independent estimates for the last
column. Each verdict above uses just one estimate.

| Build | Order | First native | Repeat native | Two-load estimate |
| --- | --- | ---: | ---: | ---: |
| GCC columns | Local | 19.84 | 20.93 | 11.33 |
| GCC columns | Random | 36.78 | 39.64 | 11.28 |
| GCC records | Local | 19.43 | 21.97 | 10.95 |
| GCC records | Random | 30.03 | 36.82 | 10.87 |
| Rust columns | Local | 19.84 | 22.05 | 14.69 |
| Rust columns | Random | 41.42 | 33.97 | 15.01 |
| Rust records | Local | 18.72 | 21.35 | 16.68 |
| Rust records | Random | 35.06 | 34.13 | 15.98 |

The random order takes longer on both CPUs in aggregate, but
the estimates barely change. Across all 64 inputs the two-load
client had a median time error factor of 1.23 and a 95th percentile
of 2.19 against the first recording. The worst factor was 3.26 on
GCC columns with a random order. A factor is the larger of the
predicted to observed ratio and its reciprocal, taking the worse
first estimate across CPUs.

All clients ordered the two methods correctly on the eight of
32 comparisons with a speed ratio of at least 1.25 on both CPUs.
This relative comparison cannot determine a safe time limit.

### Cost

The 256 installed measurements used 22.436 CPU seconds compared
with 2.738 seconds for the corresponding native controls, or
8.19×. All 6,400 worker responses used `wait_rusage`. The
[target-ready comparison](TARGET_READY.md) explains the limitation
for cgroup-based judging.

The saved register and two-load clients used 28.341 and 28.008
seconds respectively over 256 metered runs each in a separate
paired comparison. The two-load client used more CPU on CPU 1
and less on CPU 3. Host load varied. Compare only within a run.

## How the signal was selected

These [four pilot comparisons](trial_load_pilots.py) used return
intervals and subset sums on CPUs 0 and 2. The first compared
the pair with a saved register. All others compared their change
with the pair. The table shows each candidate's four-pass result on
the same 490 input limits and 64 submission limits settled across
both recordings. The last two columns refer to the 27 native
submission timeouts.

| Candidate | Input errors | Submission errors | Confirmed late input | Mixed input only |
| --- | ---: | ---: | ---: | ---: |
| Saved register | 22 | 5 | 22 | 0 |
| [Both address components](probe/load-pair.patch) | 14 | 3 | 23 | 1 |
| [New distant page after a nearby move and a branch change](probe/load-cold.patch) | 13 | 3 | 23 | 1 |
| [Tested operand on a branch change](probe/load-changed.patch) | 12 | 2 | 23 | 2 |
| [Tested operand on a branch change or a new page](probe/load-page.patch) | 10 | 0 | 25 | 2 |

Apply the first patch at the [saved client](https://github.com/seo-rii/durante/commit/1292f1ecd1a7cd7324e120b598bbfa41572b76db).
Apply at most one of the following three patches on top of it.
The [frozen client](https://github.com/seo-rii/durante/commit/26fd30697ce7cca3eb80875d9e9970c083c84b7c)
also rejects blocks with emulation markers and preserves the
tested operand when two addresses converge across a line boundary.
Use that version for the independent comparison. The gains observed
while choosing the signal did not carry over to the two new problems.

## Reproduce the independent comparison

Run from the Durante root. The commands below replay checked-in
archives without building or executing any submissions.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_load_pilots \
  experiments.locality.test_trial_links_worker experiments.locality.test_trial_links_results
python3 -B -m experiments.locality.trial_load_pilots > pilots.json
python3 -B -m experiments.locality.trial_links_worker > links-worker.json
python3 -B -m experiments.locality.trial_links_worker --reports > links-reports.jsonl
python3 -B -m experiments.locality.trial_links_results > links-results.json
```

For new measurements use new paths and the
[target-ready source, runtime and image](TARGET_READY.md#reproduce-the-comparison).
Use equal-length resolved paths for the two direct clients
`SAVED` and `TESTED`, and the v15r1 runner for `DRRUN`.

```sh
python3 -B -m experiments.locality.trial_ready --group links-grid --prepare links.jsonl.gz
for cpu in 0 2
do
  for phase in first installed repeat
  do
    action=--ready-links-grid-native
    if [ "$phase" = installed ]; then action=--ready-links-grid; fi
    taskset -c "$cpu" bash experiments/locality/capture_long.sh \
      "$AONOHAKO" "$INSTALL" "$IMAGE" "$cpu" "links-$phase-cpu$cpu" "$action" links.jsonl.gz
  done
done
for cpu in 1 3
do
  taskset -c "$cpu" python3 -B -m experiments.locality.trial_tested_pairs \
    --cohort links-grid --cpu "$cpu" --drrun "$DRRUN" --base "$SAVED" --plus "$TESTED" \
    --capture "tested-loads-links-grid-cpu$cpu.json.gz"
done
```
