# Short breadth-first coin searches across independently scaled arrays

The previous four-input calibration assigned the breadth-first solver a 2.401 ms intercept when pricing its most frequently executed loop branch. Its four native reference times ranged from 5.079 to 12.888 ms. A later small modular input finished in 1.935–2.034 ms natively in the standalone study. Reanalysis of those already published inputs suggested that estimating visits with a smaller fixed intercept and accounting for the visited array could improve short-run forecasts. Those inputs are motivation for the new panel. [Previous standalone results](../contest_loop_clock/README.md) · [Corresponding public judge measurements](https://github.com/seo-rii/aonohako/pull/234)

## Inputs and measurement

Use the same static x86-64 frontier executable, the same x86-64-v2 loop-profile client, and the same module-relative branch offset 16013 as the preceding study. The program allocates a byte for each amount from zero to the target, then traverses a queue of reachable amounts. Register four new calibration inputs and twelve new evaluation inputs before collecting their native or instrumented times. An ascending dynamic program computes the answer independently of the submission. Every run must return the registered answer.

On the evaluation grid, cross four denomination lists with three scale factors. Multiply the target 262139 and all six denominations by 1, 8 or 32 together. This preserves the BFS queue order and number of logical coin checks up to relabeling the reachable amounts. At the same scale, the four lists have the same allocated array length and different search workloads. Scaling also changes address spacing in the visited array. A size-dependent time difference can include both initialization and the cost of later accesses.

Run each of the sixteen inputs nine times natively and twice with the full backward-branch histogram on each of two separately booted private AMD Milan Compute Engine guests. Pin the process to CPU 1 with SMT disabled and use median whole-launch user plus system CPU as the independent reference. Different modes and inputs rotate through eleven passes. Record the complete raw histogram, wait4 results and output digests. The selected site counts both branch outcomes. Absence from a complete histogram contributes zero visits. The second boot repeats the same inputs and provides an independent timing reference.

## Frozen price comparisons

Let H be visits to module offset 16013 and A be the target plus one, in bytes. Each observation contributes one squared relative error. Constrain fitted prices and fitted intercepts to be nonnegative. The four historical observations use the original primary-boot native medians from the coin-transfer study and their archived loop profiles. The 1.312573 ms shared intercept comes from the earlier independent 34-cell work model; it is an empirical price and must be tested on short runs.

| Model in results.json | Calibration | Prediction |
|---|---|---|
| historical_hot | Four historical cases; reproduce previously published prices | Fitted intercept + price × H |
| shared_offset_hot | Same four historical cases | Shared intercept + price × H |
| shared_offset_hot_allocation | Same four historical cases | Shared intercept + price × H + price × A |
| calibrated_hot | Four historical cases plus this boot's four designated anchors | Fitted intercept + price × H |
| calibrated_hot_allocation | Same eight cases | Fitted intercept + price × H + price × A |

The primary test compares the third model against the first two on the twelve new cases. The secondary comparison measures the value of A when both models have the same four additional native calibration inputs; these are distinct from every evaluation input. Score each boot separately. Publish all forecasts and signed errors, counts within ±20%, median and maximum absolute relative error, and the change between the smallest and largest array within each family. Compare actual site counts, native variability, and the cost of an instrumented launch. All methods use a measured feature of the exact historical executable; the allocation feature additionally uses knowledge of its visited-array representation. This study makes time forecasts and does not change verdict policy.
