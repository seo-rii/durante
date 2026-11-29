# Timing predictions when graph and coin inputs change shape

Two historical native timings of the **same executable** put 14 of 16 new predictions within 20% on each of two CPU-pinned AMD Milan boots. The two misses were the binary-bundle solver on clustered coin denominations. The shared clock fitted on six earlier solver/input pairs reached 7 of 16; it had reached 16 of 18 on an earlier panel that mainly varied input size. The five measured counter medians matched between boots for all 16 new cells. Repeat/primary native medians ranged from 0.970 to 1.066. [Preregistered models and input design](protocol.md) · [Size experiment](../contest_size_clock/README.md)

| Frozen model | Within ±20%, first / second boot | Median absolute error | Largest absolute error |
|---|---:|---:|---:|
| Shared offset and scale from six old inputs | 7/16 · 7/16 | 21.3% · 21.8% | 33.4% · 33.0% |
| Shared offset and scale from the 18 size cells | 8/16 · 8/16 | 21.2% · 21.3% | 35.3% · 34.8% |
| Shared offset and separate cycles/bytes prices from the 18 size cells | 10/16 · 9/16 | 17.7% · 18.7% | 37.5% · 36.9% |
| Same independent prices, with target-problem examples excluded from training | 7/16 · 7/16 | 28.7% · 28.3% | 42.1% · 43.0% |
| Counted work anchored at two native timings of the same binary | **14/16 · 14/16** | **4.8% · 4.5%** | 34.5% · 34.5% |
| Source-operation count anchored at the same two timings (block8 and bundles only) | 7/8 · 7/8 | 4.5% · 5.1% | 20.3% · 20.2% |

Every score compares one prediction per case to the median of five whole-launch native CPU observations on that boot. The denominator stays at 16 across the two repetitions of the panel. All four static C++ executables, the runtime and the independent expected answers were fixed before timing. [Registration commit](https://github.com/seo-rii/durante/commit/e5ae1062badd83bfa0ff33d03a478a3b0916cd55) · [Per-cell observations and coefficients](results.json)

## How the errors change on the same executable

With 12,011 vertices and maximum weight 1,023, making the graph denser raised block8's native CPU from **14.24 to 18.60 ms** on the first boot and **14.10 to 18.59 ms** on the second. Both inputs make exactly 18,030,012 comparisons in the top-level block minimum search. Pricing only those comparisons gives 14.83 ms for either input. The two-anchor measured-work model captures additional work and predicts **14.55 and 19.44 ms**. Radix-heap Dijkstra also took longer on the denser graph. [Independent shortest-path and coin oracles](corpus.py) · [Both boots](results.json)

For the large coin target, changing from spread-out to clustered denominations reduced the bundle solver's first-boot native median from **60.95 to 38.23 ms** (second boot **60.57 to 38.36 ms**). The anchored work model predicted **63.85 and 27.57 ms**. Its small clustered estimate was also low, **2.76 ms** versus **4.21 ms** on both boots. The number of executions of the descending amount loop is available exactly from the denominations and target. Pricing that count from the two earlier native timings gave **60.18 and 37.08 ms** for the large cases, and **4.00 ms** for the small clustered case. The operation prices worked for all four new bundle inputs. Counting only the graph solver's global scans missed the dense/wide graph. These two source-specific diagnostics apply to their registered solvers. [Counting formulas](corpus.py) · [Predictions](results.json)

This experiment supplies full-completion forecasts. Using endpoint calibration requires native timing of an identical executable on earlier inputs. For an unseen submission, the score obtained after withholding the target problem is the relevant transfer check here. No general clock or judge decision was selected from the new outcomes.

## Reproduce

From the repository root, run the focused tests and replay. For an additional check against the original static binaries, set `DURANTE_CONTEST_PAYLOAD` to the immutable size-study archive. The full replay can also rebuild the uploaded payload and verify every file. It checks 256 serial launches, the input and output hashes, 96 combined-mode terminal records and live pages, CPU affinity, distinct boot identities and resource cleanup. [First boot receipts](evidence/primary/cloud.json) · [Second boot receipts](evidence/repeat/cloud.json)

```sh
PYTHONPATH=. python3 -B -m unittest discover -s experiments/contest_shape_clock
python3 -B experiments/contest_shape_clock/replay.py
python3 -B experiments/contest_shape_clock/replay.py --previous-payload /path/to/size.tar.gz --payload /path/to/shape.tar.gz
```
