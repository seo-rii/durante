# Separate user and kernel CPU calibration

Linux wait4 reports how much CPU a submitted process spends in user code and in the kernel. A single ratio fitted to their sum conflates two costs which can differ across hosts. This experiment calibrates those two measured components independently and applies the same formula to every submission. There are no problem or language coefficients.

In two earlier enrollments one common total-RSS clock with separate component prices put 16/16 and 24/24 submissions within ±30% of ordinary pinned CPU time. Those outcomes were known during model development. The largest absolute errors were 25.17% and 21.05%. Both historical comparisons use total peak RSS, which wait4 returns at process exit. The prospective trial uses a new Cloud Run fleet, a new pinned GCE boot and eight submissions on problems held out of both historical studies. [Previous common-clock experiments](../anonymous_pages/)

## Results on the new cohort

**All 32 estimates were within ±30% of the ordinary pinned GCE medians.** The worst error was +26.03% on Erlang subset sum (402.056 ms charged, 319.021 ms native). The eight new grid BFS and Fenwick submissions all passed. Their worst error was −21.70% on Erlang BFS. This was one prospectively enrolled five-worker cohort and one new native boot. [Public freeze](https://github.com/seo-rii/durante/commit/cb1d0341996cafd44bc88532eb035d5345cb9acf) · [All measurements and predictions](results.json)

| Model | Historical cohort A | Historical cohort B | New cohort | Worst new error |
| --- | ---: | ---: | ---: | ---: |
| Scaled total CPU | 14/16 | 19/24 | 29/32 | +91.08% |
| Shared CPU scale, total-RSS correction | 15/16 | 23/24 | 32/32 | +25.86% |
| Separate user and system CPU scales, same correction | 16/16 | 24/24 | 32/32 | +26.03% |

Both page-corrected models passed the new cohort. Their difference appeared on the two historical enrollments. Cohorts had overlapping workloads, so these counts cannot be added and treated as independent programs. In the prospective cohort 151 of 160 individual worker/target medians met the threshold. The enrolled five-worker aggregation is part of this result. [Historical raw-journal replay](history.json) · [Per-worker estimates](results.json)

| Workload | JVM | Erlang/OTP | PyPy | Node.js |
| --- | ---: | ---: | ---: | ---: |
| Subset sum | +13.93% | +26.03% | -9.70% | -12.59% |
| Euler trail | -5.36% | +3.01% | +12.88% | +6.43% |
| IOI Dreaming, path | +13.04% | +10.94% | +11.59% | +5.33% |
| IOI Dreaming, forest | +9.04% | +6.04% | -0.50% | +5.90% |
| KMP | +16.49% | -21.89% | -8.05% | -4.48% |
| LCS | +6.89% | -18.06% | -0.07% | -7.90% |
| Grid BFS | +7.63% | -21.70% | -3.89% | -0.42% |
| Fenwick updates | -18.17% | -12.45% | -6.08% | -1.95% |

A separate JVM started with the actual enrolled flags before timed work. HotSpot selected a 32 MiB initial heap on each of the five 2 GiB Cloud Run services and 252 MiB on ordinary GCE. The maximum heap was 512 MiB and Serial GC was active everywhere. The same JVM executable can choose different settings when the memory limit changes. Each boot records its effective flags and runtime identity. [Cloud Run example](evidence/h0/identity.json) · [Pinned GCE identity](evidence/gce/identity.json)

All 840 Cloud Run and 224 GCE processes returned their registered answers. The five private services and five revisions, the temporary GCE VM and its boot disk returned HTTP 404 on independent checks. The 32 predictions for all three models were also saved from Cloud Run receipts before the reference collector returned its data. This benchmark exercised native process measurements. A judge using this clock still needs to validate the actual submission and calibration endpoints and distinguish a completed measurement from a cutoff. [Cloud Run audit](evidence/cloud-audit.json) · [Cloud Run cleanup](evidence/cloud-deletion.json) · [Native audit](evidence/gce/audit.json) · [GCE cleanup](evidence/gce/independent-deletion.json)

## Prospective protocol

Register all five Seoul Gen2 Cloud Run workers, with one vCPU, 2 GiB of memory and one instance per service. Enroll no replacements. Start a private AMD Milan n2d-standard-4 in asia-northeast3-a with SMT disabled. Pin the native reference process and its children to CPU 1. All six hosts use the same image, workload bytes and runtime executables. Cloud Run uses the existing standardized settings, including disabled transparent huge pages and a 4 MiB PyPy nursery. GCE runs with its ordinary settings. The JVM uses its original launcher flags on both platforms.

For each of the same 24 boot control inputs, compute the median user CPU and the median system CPU separately. The reference is the frozen standardized seven-run GCE control journal from Aonohako. Each worker runs each control three times. For each component, take the median of its 24 reference-to-worker ratios. A nonpositive required control median makes that worker's component clock unavailable. The estimator never substitutes new inputs or removes a worker.

Compute the user and system charges by multiplying each observation by its component's worker scale. From the system charge subtract 13,852,773 / 9,344 ns per page, down to a minimum of zero. The charged page count is the lesser of wait4 minor faults and wait4 peak resident KiB divided by four. Add the user charge. Take each worker's median across three observations and the second-smallest of the five worker medians. Compare against seven ordinary GCE executions per target. This clock needs no periodic sampling, application instrumentation or coefficients fitted to a target.

Two baseline comparisons use the original worker scale from total CPU on the same 24 controls. One charges scaled CPU alone. The other applies the same total-RSS page correction. On all runs, the submitted process must return the enrolled output. The trial uses the previous 24 targets and adds grid BFS and Fenwick updates in JVM, Erlang/OTP, PyPy and Node.js at the common lite tier. The 840 Cloud Run and 224 GCE executions are frozen before provisioning. Acceptance requires all 32 primary estimates to be available and within ±30% inclusive of ordinary pinned GCE CPU time. Report the 24 previous and eight new targets separately and retain every enrolled worker, including unsupported ones.


## Reproduce

From this directory run `python3 score.py` under Python 3.11 or newer to regenerate `results.json` from the six frozen journals. Run `python3 -m unittest discover` for the scoring and coverage regressions. To verify both historical comparisons, run `python3 history.py --aonohako /path/to/aonohako --check history.json` with a checkout containing the archived standardized GCE evidence commit identified in the registration.
