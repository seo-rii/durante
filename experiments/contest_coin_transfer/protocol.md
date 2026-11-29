# Known solutions and a held-out breadth-first solver

At the public judge's 120 ms coin cutoff the breadth-first (frontier) submission finished with about 117 ms of virtual work. Its native controls took about 24–25 ms. Here we measure previously unseen inputs for that executable alongside two previously calibrated submissions. This test covers completed standalone executions on CPU 1. The public requests used a separate worker and controller. [Public judge experiment](https://github.com/seo-rii/aonohako/pull/231)

Freeze four new denomination inventories, their input hashes and independent answers in the registration. Run each input on the same frontier, bundles and residue binaries used in the public experiment. Use the combined-mode Durante runtime from the shape experiment. Repeat the 12 cells on two freshly booted private AMD Milan instances with SMT disabled. Five native and three combined launches per cell yield 96 serialized trials per boot. Retain all native CPU observations and all complete counter records.

## Models

Use only the *primary* native medians from the 18-case size ladder and 16-case shape experiment to fit these models. No previously measured frontier times or new input timings enter the fits. Give each previous solver/input cell equal weight. For cycles and bytes, minimize squared relative error with a common nonnegative offset and nonnegative prices.

* **Public prices** apply the registered v13 coefficients to the standalone instruction and REP-byte counts. Round up to whole nanoseconds. This compares the pricing rule on the new full observations. It does not replay a request or a cutoff prefix.
* **Shared** fits cycles and operand bytes across all 34 earlier cells. All twelve test cells can use it, including the four frontier cells whose executable was absent from training.
* **Binary fit** applies the same three-parameter fit separately to the seven historical inputs of each known executable, including the earlier variation in coin spacing. Compare it with **two anchors**, the line in connectivity-priced work through the small and large historical timings of that executable. Both cover eight test cells.
* **Bundle iterations** uses the two historical endpoint timings and the exact number of iterations of the descending amount loop. This source-specific diagnostic covers four cells.

Scores are measured against the native CPU median separately on each boot. Report signed cell errors, number within ±20%, and median and largest absolute relative errors by solver and model. Compare denominators explicitly. Raw observations from different boots are replicates of the same solver/input cells. The per-binary fits require native timing of the identical executable.
