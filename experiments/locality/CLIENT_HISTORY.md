# What does the full experimental client cost?

The [scaled index comparison](INDEXED_STREAM.md) found a repeated
improvement on a new program. That test measured the cost of one
additional change. To measure the accumulated effect of all changes,
run the **installed v15r1 library** and the **full experimental
library** as direct clients under the same engine. Keep the installed
worker's historical reports separate. The worker and the direct
baseline use identical library bytes but have different launch paths.

## Follow-up plan before the direct baseline runs

Use the [nine original schedules](trial_indexed_baseline.py) in full,
including programs for which the worker has no matching native grid.
Use v15r1, the original sampling settings, the frozen model and its
worker conversion for both libraries. Keep paths equal in length,
leave ASLR enabled and pin the runs to CPUs 0 and 2. Each case runs
ABBA or BAAB with the opposite order and reversed case order on the
other CPU. Keep the original number of native controls on each side.
Check 2,380 cases across 78 problems. The 25,696 launches include
9,520 for each library and 6,656 native controls.

Report total metering CPU time, the median per-problem ratio and
a 95% interval from 10,000 resamples of whole problems. Use the
same 2,220 eligible cases and original server on 75 problems for
accuracy. Keep the 160 direct-only cases in the cost comparison.
Check both missed and false timeouts and retain mixed native decisions
separately. Do not pool timings across client pairs or use the
target-ready server's later workloads to fill gaps in these schedules.

All of these earlier problems have been seen before. This is a
retrospective regression and cost check. It cannot establish how
well the experimental library generalizes to an unseen program.
