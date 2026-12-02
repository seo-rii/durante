# A native price for first-touch page faults

Can a price measured on one pinned reference CPU explain the memory-policy error of a problem-independent Cloud Run clock? The existing five-worker clock met ±30% on 14 of 16 archived managed submissions against ordinary GCE settings. Its largest error was +89.42% on Erlang subset sum. A common linear discount per minor fault could not bring Erlang and Node subset sum into range simultaneously. This experiment caps the count of discounted faults at the number of 4 KiB pages in the process's peak resident set. [Original submissions and raw observations](https://github.com/seo-rii/aonohako/pull/280) · [Prior comparisons](https://github.com/seo-rii/aonohako/pull/277#pullrequestreview-6141447383)

## Result on the ordinary GCE reference

The directly measured price was **1,482.53 ns per avoided minor fault**. All seven pairs qualified. Each ordinary-page loop incurred 65,536 minor faults and each huge-page loop incurred 128. All fourteen loops completed the same writes without major faults. The VM and its boot disk both returned HTTP 404 on independent checks after collection. [Native observations](evidence/gce/raw.jsonl) · [CPU identity and audit](evidence/gce/audit.json) · [Deletion receipts](evidence/gce/independent-deletion.json)

The correction put **15 of 16** submissions within ±30% of ordinary pinned CPU time. The existing shared clock put 14 of 16 within tolerance. Erlang subset sum moved from +89.42% to −20.02% and PyPy Euler trail from +30.45% to +8.52%. Node subset sum moved from −24.55% to **−30.76%**, just outside the registered maximum. The eight IOI Dreaming submissions all remained within tolerance. This is a retrospective test on five recorded Cloud Run workers with one newly measured common price. It does not qualify a new verdict clock. [Exact per-case estimates](results.json)

| Submission | Ordinary GCE ms | Original error | Corrected error |
| --- | ---: | ---: | ---: |
| Erlang · IOI Dreaming, path | 710.70 | +19.95% | +13.37% |
| Erlang · IOI Dreaming, forest | 666.04 | +16.07% | +10.31% |
| Erlang · Euler trail | 1604.09 | +27.74% | +12.81% |
| Erlang · Subset sum | 318.39 | +89.42% | -20.02% |
| Node.js · IOI Dreaming, path | 310.00 | +18.30% | +8.15% |
| Node.js · IOI Dreaming, forest | 297.76 | +15.33% | +4.58% |
| Node.js · Euler trail | 537.83 | +16.90% | +2.62% |
| Node.js · Subset sum | 536.03 | -24.55% | -30.76% |
| JVM · IOI Dreaming, path | 124.24 | +26.99% | +18.77% |
| JVM · IOI Dreaming, forest | 120.41 | +12.98% | +4.63% |
| JVM · Euler trail | 452.37 | +13.12% | +9.98% |
| JVM · Subset sum | 513.54 | +27.82% | +25.56% |
| PyPy · IOI Dreaming, path | 180.61 | +20.10% | +7.49% |
| PyPy · IOI Dreaming, forest | 172.28 | +0.03% | -12.70% |
| PyPy · Euler trail | 469.18 | +30.45% | +8.52% |
| PyPy · Subset sum | 252.89 | +21.18% | +12.64% |

## Calibration and scoring

On one private Compute Engine VM, run seven pairs of native processes pinned to CPU 1 of an AMD Milan machine with one thread per core. Both processes first-write one byte per 4 KiB page of a 256 MiB aligned anonymous mapping. The first asks the kernel to use ordinary pages and the second requests transparent huge pages. Inspect the actual mapping after each loop. A qualifying pair must show zero and 256 MiB backed by transparent huge pages respectively, the correct checksum and no major faults during the timed loop. Divide the difference in process CPU time by the number of minor faults avoided. At least four qualifying pairs and a positive median price are needed to score the candidate. [C source](touch.c) · [Original calibration protocol](calibration.json) · [Frozen inputs and acceptance criteria](registration.json)

Use the same measured price for every language, submission and worker. Cap the deducted time at the worker's scaled system CPU. Three native runs determine each worker median and the second-smallest of five scaled medians determines the estimate. The comparison uses the archived ordinary GCE median of seven real executions. The acceptance criterion is a maximum absolute error of 30% across all sixteen submissions.

The archived targets and their outcomes were already known. In a retrospective capacity check a price chosen from 805 to 1,301 ns/page could place all sixteen within tolerance. A separate local EPYC 7B12 measurement previously had zero qualifying pairs on one boot and seven on a fresh boot. Its directly measured price of 1,772.04 ns/fault put 14 of 16 within tolerance, with a worst error of 31.97%. The new GCE price is determined entirely by the native paired processes. This study measures transfer to these known submissions.

## Reproduce the comparison

Run these commands from this directory with Python 3.11 or later and a local Aonohako clone containing commit `f64dbb899f90eab07fa1cd0922a95020b02d63be`. The replay checks the hashes of the archived registration, five Cloud Run journals and the GCE journal. It reconstructs each paired calibration from waited process counters and the measured CPU-clock interval. The two local evidence directories can be checked with the same command.

```sh
python3 -B -m unittest test_score
python3 -B score.py --aonohako-repo /path/to/aonohako --check results.json
python3 -B score.py --aonohako-repo /path/to/aonohako --evidence evidence/local-fresh
```

The native calibration executable is reproducible with Debian GCC 12.2.0-14+deb12u1 and `gcc -O2 -Wall -Wextra -Werror -o touch touch.c`. The frozen capture driver and ELF are in the [calibration kit](calibration-kit.tar.gz). The replay checks per-pair eligibility from the recorded mapping and counters, including the minimum of four qualifying pairs, before applying a measured price.
