# Connectivity clock forecasts on three other problems

The published connectivity fit predicts time within 20% of native CPU on one of six additional solver/input pairs. Its largest underestimate is 88.6% on the short residue implementation. A weighted comparison using four programs shows that changing the prices alone cannot bring all six within 20% of their observed native times.

Each row uses the median of four direct, whole-launch native CPU times on the same pinned Milan CPU and the median counter values from four optimized runs. The reference and optimized counter values matched on every repetition. The coefficients came from twelve earlier dynamic-connectivity cells. Neither the coefficients nor the six solver/input pairs were selected using these timing results. The accuracy analysis is an additional diagnostic on the direct cost panel. The six programs had appeared in earlier judge studies. [Original fit](../../connectivity_latency/README.md) · [Registered direct cost panel](protocol.md)

| Problem / solver | Native median ms (min–max) | Cycles + bytes ms | Signed error |
|---|---:|---:|---:|
| 20011 / radix | 6.78 (6.53–10.44) | 3.63 | -46.5% |
| 20011 / block8 | 40.38 (37.84–42.69) | 22.52 | -44.2% |
| 2879 / block-myers | 1.90 (1.84–1.96) | 0.65 | -65.7% |
| 2879 / one-row | 16.52 (16.16–17.37) | 15.44 | -6.5% |
| 3610093 / residue | 1.58 (1.56–2.39) | 0.18 | -88.6% |
| 3610093 / bundles | 217.98 (209.39–228.41) | 263.01 | +20.7% |

| Published model | Within ±20% | Median absolute error | Worst absolute error |
|---|---:|---:|---:|
| Fixed 178282 per million | 0/6 | 64.7% | 159.9% |
| Fixed 444139 per million | 0/6 | 171.0% | 547.5% |
| Instructions | 1/6 | 60.3% | 91.1% |
| Static cycles | 1/6 | 56.6% | 91.7% |
| Operand bytes | 1/6 | 50.6% | 87.7% |
| Instructions + bytes | 1/6 | 42.2% | 88.4% |
| Static cycles + bytes | 1/6 | 45.4% | 88.6% |

| Nonnegative model | Fast / slow solver | Native ratio floor | Model ratio ceiling | Error lower bound |
|---|---|---:|---:|---:|
| cycles + bytes | 2879/one-row / 20011/block8 | 2.179 | 1.478 | 19.2% |
| instructions + movs + stos + cycles + bytes | 2879/one-row / 20011/block8 | 2.179 | 1.478 | 19.2% |

Four-cell witness: weighted native floor 1419.874 ms, ceiling 851.900 ms, unavoidable maximum error 25.001%.

## What changing the prices can achieve

The two-case ratio bound in the table assumes a nonnegative fixed intercept. The four-case bound below also allows a negative intercept because the total weights match.

Write a linear clock as a fixed intercept plus nonnegative prices on instructions, MOVS bytes, STOS bytes, latency cycles and operand bytes. Take the weighted sum of 27 block8 and 61 radix launches on the left, and 85 block-myers and 3 bundles launches on the right. There are 88 launches on each side, so the fixed intercept contributes equally. For every counter, even the largest observed left-hand total is at most the smallest right-hand total. Any clock of this form must give the left side no more time than the right side. These are arithmetic weights on the four measured cases.

Native time orders the sums the other way even at their most favorable observed extremes. If every prediction has relative error at most *e*, the native lower sum multiplied by *(1 − e)* must fit below the native upper sum multiplied by *(1 + e)*. The resulting lower bound applies to the largest individual error on these four programs. The weights were chosen after examining the readings. Native ranges cover four observations per program on this boot. The bound applies to the specified whole-launch measurements and linear clock family.

Run `python3 -B clock_transfer.py` from this directory to verify the source records and reproduce all tables and bounds. Positive signed error indicates an overestimate. All seven price sets are those evaluated in the original study. Each solver/input pair has equal weight in the model-error summary.
