# Simulated cache and branch events across 92 native contest inputs

This diagnostic tests whether one price trained on twelve native contest inputs transfers to two fixed sets of forty. The 92 inputs and seven ordinary CPU1-pinned Milan reference measurements per input come from the previously registered direct-feature study. Their timing labels and the earlier clock errors were already known. There is one fitting rule for all program sources, languages and input sizes. This study changes no production component.

Prior experiments fit simulator features within one task and implementation family. On IOI Wall, a branch-miss calibration improved the prediction for three new operation orders. On Scrivener, a last-level read-miss calibration improved on two endpoint references but changed the ordinary Durante absolute error by about 0.006 percentage points on both machines. Those experiments did not measure transfer between these twelve algorithms. [Wall](../../docs/GCE_WALL_BRANCH.md) · [Scrivener](../../docs/GCE_SCRIVENER_CACHE.md)

## Acquisition

Use one fresh single-thread-per-core AMD Milan GCE guest, with each submitted process and the profiler pinned to logical CPU 1. Use the registered ordinary ELF, stdin and expected stdout bytes. The reference times come from separate ordinary guests. Capture the CPU, affinity, guest image, boot, artifact and exact tool identities, complete stdout identity, exit status, profiler and target CPU together via wait4, elapsed wall time and independent guest/disk deletion. No submissions share the profiler process.

Valgrind 3.19.0 Callgrind runs one case per process with cache and branch simulation and per-instruction positions. I1 and D1 each have 32,768 bytes and 8 ways. LL has 33,554,432 bytes and 16 ways. All use 64-byte lines. Read the program-wide `summary:` by its `events:` header as the authoritative counter vector. Preserve `totals:` and per-PC reports separately for later analysis. Simulated events reflect this model and tool's execution path. They cannot be interpreted as actual hardware misses.

Use the order and per-case watchdog in the registration. The per-case wall allowance in seconds is 20 plus the ceiling of 60 times the existing CPU reference in seconds, clipped to [30,240]. The 92 maxima sum to 5,050 seconds. Enrollment allows 120 minutes total for provisioning, measurement, transfer and cleanup. Censored, incorrect, unsupported and unavailable observations stay in the denominator with their original status. Incomplete target data yield no event estimate.

## Models and tests

The primary features are Ir, D1mr + D1mw, DLmr + DLmw, Bcm + Bim and the constant 1. Fit five nonnegative coefficients to minimize the maximum absolute error relative to each pilot's median ordinary time. The objective measures each case equally. Require all twelve pilot counters for primary fitting. Use the resulting model unchanged on the longer mixed forty and the shorter forty. Report every error, each split's inclusive ±30% pass count, the median and maximum instrumented cost relative to ordinary CPU, and all failed readings. A successful transfer requires 80/80 within the band.

A secondary work-volume model uses Ir, Bc + Bi, Dr, Dw and 1. It follows the same training and test schedule. These four event volumes can in principle be aggregated for an entered basic block without tracking individual cache addresses. A successful comparison would still need a separate implementation and live validation in the production meter.

The exploratory whole-family check fits the primary model to qualified cases from every other algorithm, then predicts all cases in the excluded algorithm. Record the fitting names and missing-training list in every fold. These fold-specific coefficients diagnose transfer and are never used as per-problem clocks. Fit using SciPy HiGHS and verify the primal/dual certificates with exact rational arithmetic to one part in a billion. The certificate replay applies the recorded coefficients to the original case counts without asking a new numerical solver to choose among equivalent optima.

This is a native-only feature experiment. The preregistered independent six-runtime corpus remains untouched. [Price and comparison code](score.py) · [Frozen identities and schedule](registration.json)
