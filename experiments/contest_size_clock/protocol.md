# Time prediction across input sizes

Use the six unmodified C++ executables from the direct cost study on main at c5b5b49. The panel contains shortest paths (radix and block8), edit distance (block-myers and one-row) and bounded minimum coins (residue and bundles). Supply three deterministic new valid inputs per problem, shared across its two solvers. Freeze all bytes, reference answers, the eight-run schedule per cell and the code for model scoring before measuring native time. Check the identity of each ELF and the combined-mode library against the direct experiment. [Earlier cost and clock measurements](../operand_state_cost/direct/README.md)

## Observations

Use a private SMT-off GCE Milan CPU 1 and the reference x86-64-v2 setup. Record five whole-launch native CPU observations and three whole-launch combined-counter observations per solver/input cell, for 144 serial trials. Retain the original terminal records, live page, wait4 user/system CPU, monotonic elapsed time and answer digests. The guest checks all answers. The replay verifies the registered inputs, schedule, raw records and resource cleanup. Report medians and ranges for native CPU and counters. Each cell receives equal weight in the score; no trial is dropped for being slow.

## Frozen models

Let W be the predicted nanoseconds from the connectivity cycles-plus-bytes fit in the earlier connectivity_latency guest's fit.json. Let T be the native CPU median. The following models use only evidence that predates these new inputs:

* **Connectivity** uses W directly.
* **Pooled affine** applies a shared nonnegative offset and a nonnegative multiple of W. Fit both on the six prior solver/input medians in the direct comparison by minimizing the sum of squared relative errors. Only one prior input per solver is available.
* **Other problems** uses the same affine fit while excluding both old solvers from the target problem. This checks transfer when the calibration has not seen that problem or its binaries.
* **Same binary** multiplies W by the ratio of native time to W on the one historical input measured with that ELF. This model requires prior native timing of the identical executable.

Report the number within 20% of the native median, median and maximum absolute relative error, and signed error per cell. Break the scores down by problem and size. The native range is a descriptive spread on this machine. None of the prices are fitted to the new native timings. No threshold in this study changes the judge.

## Within-binary interpolation

As a separate retrospective diagnostic, use only the small and large native medians of each ELF as endpoints. Predict its medium median by linear interpolation in W. Report the medium error and whether W lies between those endpoints; an equal endpoint work value makes the interpolation undefined. This diagnostic asks whether two native measurements of the same ELF explain an unseen scale better. It cannot qualify an arbitrary submission. A fitted offset or a short-run discrepancy alone does not identify startup or cache effects.
