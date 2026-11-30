# Does one reference workload improve native CPU portability?

Treat the median native CPU on the first pinned AMD Milan boot as the operational reference for each submission/input. Compare each individual execution on a second Milan boot and separately on an Intel boot to that reference. These comparisons test reproducibility on like hardware and portability to different hardware. They do not establish an architecture-independent true time.

Freeze all inputs, program and answer hashes, incumbent clock estimates, launch orders and analysis before booting any guest. Run nine fixed reference anchors per guest, then seven cycles over twenty solution/input pairs. Interleave one execution of the same reference immediately before and after each solution. Rotate program order across cycles and boots. Pin every single-process static ELF to CPU 1, disable SMT, and use the same OS image and compiler target. CPU includes native user and kernel time for the process launched through setarch.

Compare four methods against the same Milan target.

- Raw native uses each observed solution CPU time.
- Boot normalization multiplies target-host time by the ratio of the two boots' median initial reference anchors. This makes the controls reusable across submissions.
- Local normalization uses the primary boot's median initial reference divided by the mean of the neighboring reference times on the test boot.
- The incumbent is the frozen historical ELF-specific estimate, including the previously fitted residue fallback price. Unknown ELF or outside-range cases abstain. Report coverage, plus native-method results for the same priced subset.

Report cell-median absolute percentage errors, worst error and count within ±20%. Separately compare every single run to two reference deadlines at 95% and 105% of the primary median, including stable-side results where all seven primary samples land strictly on one side of the deadline. CPU equal to a deadline is within. These are post-completion deadline comparisons constructed from primary measurements, with no live TLE. Report first-vs-second Milan results separately from Intel, including costs for two extra reference processes per solution, and show per-cell results for all methods.

To recommend normalization over raw native, require a lower cell-median absolute percentage error **and** fewer incorrect single-run stable-side decisions on both independent test boots with equal coverage. Ties do not count as improvement. One performance-sensitive reference program cannot be assumed to track different memory, branch and arithmetic workloads uniformly.

A secondary native recheck simulation uses only chronological repetitions 0–2 per cell. For each of the same two deadlines, keep the first raw native decision unless that sample lies within 5% of the deadline (inclusive). In the band, replace the first measurement with the median of the first three raw runs. Compare against using the first measurement alone and always taking the median of three. Report counts of extra runs, errors and stable deadlines per host. Replays were interleaved across cases and all runs completed, so this simulation does not measure the effect of an actual live timeout or immediate retry.
