# What one residue-DP iteration costs

The previous residue clock measured the heap path but had no price for the amount-DP fallback. Its three fallback errors reached about 79% on the old held-out panel. One additional count is available from the same original histogram. The primary boot of that panel supplied three calibration medians. Subtracting the frozen heap forecasts and fitting through zero gave **1.01675 ns per fallback iteration**. The executable, heap intercept, heap price and observer stayed fixed. [Training evidence](../coin_solver_clock/README.md) · [Frozen model derivation and diagnostic CLI](model.py)

The new inputs use four different coin inventories with three sizes each. Every input is solvable and reaches fallback. The oracle, branch counts and all 12 forecasts were recorded before collecting 168 native and 48 complete instrumented runs on two new CPU-1, SMT-disabled Milan boots. [Frozen forecasts](capture.json) · [Source inputs](corpus.py) · [Qualification threshold](protocol.md)

| Held-out result | First boot | Second boot |
| --- | ---: | ---: |
| Heap-only estimate within ±20% | 1/12 | 0/12 |
| Cross-program fallback price within ±20% | 6/12 | 6/12 |
| Fitted residue fallback price within ±20% | **10/12** | **11/12** |
| Fitted median absolute percentage error | 3.08% | 4.40% |
| Fitted worst absolute percentage error | 22.09% | 21.30% |
| Median histogram CPU / native CPU | 9.13× | 9.14× |

The fitted clock met its prespecified coverage and worst-error thresholds on both boots. Each of the three inventory families with at least five denominations was within ±20% at every size on both hosts. With just three denominations it reached 1/3 and 2/3 respectively. At the largest size it predicted 5.533 ms, underestimating native CPU by 22.09% and 21.30%. The medium case was 20.69% and 18.20% low.

The original heap branch had zero visits on the three-denomination cases. The fitted equation still charges the historical intercept and the amount-loop iterations. Its remaining error reflects work the two-counter equation cannot distinguish. In particular, the observations do not isolate the cost of the coin-1 dependency from heap and initialization costs. Use the diagnostic for the exact registered executable on the documented reference CPU. The judges use their separately qualified policy.

```sh
python3 -B experiments/residue_fallback_clock/model.py \
  --executable /path/to/registered/bin/residue --registered-files /path/to/registered --stdin case.txt
python3 -B experiments/residue_fallback_clock/replay.py
```

The CLI verifies the supplied residue ELF and returns the fitted time in `forecast_ns` along with both comparator estimates, observed branch counts and model/source identities. A zero fallback count gives the original heap forecast. Unrecognized binaries are rejected before execution. Pass `--payload` and `--registered-files` to the replay for a full byte-level package reconstruction. [Per-input timings and errors](results.json) · [Both original measurement archives](evidence)
