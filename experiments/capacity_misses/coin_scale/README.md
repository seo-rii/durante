# Cross-boot input-size calibration for minimum coin change

Can two native measurements of a known submission predict its CPU time at a new input size? On two CPU-pinned AMD Milan guests the median absolute prediction error dropped from **20.02% to 6.56%** and **18.45% to 6.05%**. Both affine estimates recovered the same wrong timeout at 16 ms, but coin-first extrapolation exceeded the registered 20% error ceiling on the primary boot. The two-boot acceptance criterion failed.

| Validation boot | Held-out solver and target | Native median (ms) | High-anchor scalar error | Two-anchor error |
| --- | --- | ---: | ---: | ---: |
| Primary | Coin-first, 131,101 | 1.426 | −27.90% | −4.78% |
| Primary | Coin-first, 2,097,169 | 12.286 | +32.73% | +22.00% |
| Primary | Amount-first, 131,101 | 2.799 | −11.10% | +0.89% |
| Primary | Amount-first, 2,097,169 | 35.325 | +12.14% | +8.34% |
| Repeat | Coin-first, 131,101 | 1.354 | −24.14% | +4.41% |
| Repeat | Coin-first, 2,097,169 | 12.407 | +31.31% | +18.85% |
| Repeat | Amount-first, 131,101 | 2.847 | −12.75% | −0.57% |
| Repeat | Amount-first, 2,097,169 | 35.430 | +11.60% | +7.69% |

Each column uses the seven-run native medians at 32,771 and 524,309 **from the other boot** for that exact solver. The scalar uses just the high anchor. The affine model extends the line through the two (instruction count, native CPU) anchors. Both models use a separate Durante instruction count from each new input. The fixed limits of 1, 2, 4, 8, 16, 32, 64 and 128 ms yield 32 native-determinate decisions per boot. The scalar got 31/32 and the affine rule got 32/32 on both boots. The scalar's primary coin-first prediction was above 16 ms although the actual median was 12.286 ms. Coarse limits can conceal a substantial error even when every verdict agrees.

The task takes the target and an unlimited set of positive coin denominations. One C++20 program iterates coins before amounts, the other iterates amounts before coins. Both allocate a full dynamic-programming array and follow the denominations read from stdin. Every registered target uses the same six powers of three, permitting an independent exact oracle: any three equal coins smaller than the largest can be exchanged for one coin of the next denomination. Program output, inputs, identical solver hashes across all four sizes and each guest's complete execution schedule are verified.

The fitted intercepts were 0.44–0.52 ms, including startup and all fixed work. Raw target size substituted for instruction count in the same two-point model gives predictions within **0.12 µs** on every held-out case. The two loop orders both execute almost linearly increasing instruction counts on this fixed family. The observed improvement here comes from native anchoring at two sizes; this panel provides no evidence of additional predictive value from measuring instructions instead of target size. Each instrumented run cost 2.65–45.35 times the corresponding native median over the eight cases on both guests. A previously unseen solver would need its own calibrations to apply this rule.

The [registration](https://github.com/seo-rii/durante/commit/bbebbf4c81d4b47d8bbbed20144155288e8b1dee) fixed the executable and input hashes, validation split, same-boot sensitivity, high- and low-anchor scalar controls and raw-size control before collection. Every case used seven native runs and two runs with the ordinary instruction/REP collector. A guest-wide reversed schedule on the second boot and CPU 1 affinity with one thread per core were retained. Native time is child user plus system CPU, including process startup, input and output. The kernel exec trace is checked for each run. Eight fixed input/solver pairs on two boots yielded 144 executions.

Run `python3 -B -m unittest` and `python3 -B replay.py --verify results.json` here with the existing NumPy study environment. To rebuild the payload, use `python3 -B prepare.py PATH_TO_UNPACKED_PATH_MWIS_TOOLS NEW_ARCHIVE NEW_REGISTRATION NEW_PLAN` with GCC 12.2.0. [Signed ratios and every trial](results.json) · [Guest and disk teardown receipts](evidence/cloud.json) · [Protocol](protocol.json)
