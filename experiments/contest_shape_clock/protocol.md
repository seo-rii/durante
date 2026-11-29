# Prospective transfer across input shapes

Can two native measurements of one executable predict its time on an input with a different structure? The previous size ladder found that interpolation in counted work predicted its middle size within 9% for six registered executables. The earlier ladder kept the graph density, weight range and denomination construction fixed. This experiment changes those properties while retaining four previously measured static C++ executables, the Durante runtime, and the CPU model. [Size ladder](../contest_size_clock/README.md)

## Inputs and measurements

* Shortest paths uses 12,011 vertices. With a fixed generator seed, cross two extra-edge counts (one quarter and eight times the vertex count) with two maximum weights (3 and 1,023). Run radix-heap and block-minimum Dijkstra on every input.
* Minimum coins uses two targets (47 or 387 times 3,019, minus 1,008) and two six-denomination inventories, each with largest coin 3,019. Cross both targets with both inventories and run the residue and binary-bundle submissions on every input.
* The corpus generator produces the exact input bytes and an independently computed answer for each cell. The registration records those hashes, the runtime, ELF hashes and trial schedule. Collect five native and three combined-mode launches per cell on each of two separately booted private AMD Milan instances. Pin to CPU 1 with SMT disabled. The design has 16 solver/input cells and 128 timed launches per boot. Keep every registered trial and compare native process CPU medians separately on each boot. The second boot checks repeatability under this machine configuration.

## Forecasts fixed before collection

Let W be the connectivity estimate in nanoseconds computed from the median latency-bound cycles and nominal memory-operand bytes. Freeze the original prices, pooled coefficients and small/large calibration values using the primary size-study results, SHA-256 `8d976525b454ac22fd08eca632131cb07d0394587a54c8c17f19fb33eea17569`. No new native observation enters any forecast on either boot.

1. **Pooled** uses the shared offset and slope fitted on six earlier solver/input timings. It requires no native timing on the new inputs.
2. **Anchored work** draws a line through each executable's two historical points (W, median native CPU). Apply it to the new W. Record the position on the line, including extrapolations outside [0, 1].
3. **Anchored operations** uses the same historical native endpoints with one source-specific operation count as the independent variable. For block8, count comparisons inside the global minimum-block search. For bundles, count iterations of the innermost amount loop. See the corpus generator for the exact count. This diagnostic is available for eight solver/input cells. It tests whether pricing that specific operation explains unseen changes in workload. It requires knowledge of the registered implementation.

Report each prediction, signed relative error (forecast/native − 1), the fraction within ±20%, median absolute relative error and largest absolute relative error. Show separate solver scores and native variability from the independent boots. Interpret repeated measurements as the same 16 cells. Any retrospective explanation or prospective scoring change belongs after these frozen results. Verdict decisions and timing for previously unseen executables need separate evidence.
