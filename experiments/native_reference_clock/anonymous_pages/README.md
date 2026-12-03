# Prospective ordinary-CPU clock comparison

The single clock scored **23 of 24** within ±30% of ordinary CPU time on a new pinned Milan reference. All eight unseen KMP and LCS submissions passed. JVM subset sum was charged 698.833 ms against 527.679 ms (+32.44%), missing the upper limit by 12.850 ms. This cohort failed the registered acceptance criterion. [Frozen protocol and artifacts](https://github.com/seo-rii/durante/commit/aa2d5f28af217f0d576bf9ec4250d5fb81f4fc7b) · [Every estimate and reference](results.json)

| Clock | Regression | Unseen | Worst absolute error |
| --- | ---: | ---: | ---: |
| Scaled CPU | 12/16 | 7/8 | 87.37% |
| Discount capped by total RSS | 15/16 | 8/8 | 32.24% |
| Discount capped by sampled anonymous RSS | 15/16 | 8/8 | 32.44% |

| Workload | JVM | Erlang/OTP | PyPy | Node.js |
| --- | ---: | ---: | ---: | ---: |
| Subset sum | +32.44% | -19.14% | -3.93% | -26.25% |
| Euler trail | +18.07% | +13.92% | +15.46% | +3.35% |
| IOI Dreaming, path | +27.65% | +11.79% | +4.56% | +20.06% |
| IOI Dreaming, forest | +21.47% | +8.54% | +0.33% | +11.89% |
| KMP | +23.57% | -16.69% | -6.42% | +11.07% |
| LCS | +13.56% | -16.40% | +11.39% | +11.24% |

JVM subset sum used 525.208–532.244 ms in its seven ordinary GCE runs. Even deducting **all** measured system CPU on each Cloud Run observation leaves a second-of-five scaled user-CPU floor of 686.273 ms. Its upper limit was 685.983 ms. Changing the page price or RSS cap alone therefore cannot pass this target while retaining the registered scales and aggregation. Cloud Run and GCE also differed in the memory this JVM workload held. The worker supplying the primary estimate had a median sampled anonymous peak of 29,100 KiB versus 98,268 KiB on GCE. The receipts do not identify the cause of that difference. [Worker observations](evidence/h1/trials.jsonl.gz) · [Pinned native observations](evidence/gce/trials.jsonl.gz)

As a retrospective check, taking the fastest of three repetitions for both boot control and target times still scored 23/24. JVM subset sum was +31.41%. Its reference remained the median of the seven ordinary GCE runs. The original primary result uses medians throughout. [Sensitivity results](results.json)

All 720 Cloud Run and 168 GCE processes returned their registered outputs. Every target execution produced an anonymous RSS sample. The largest observed sampling gap was 102.3 ms on Cloud Run and 45.0 ms on GCE. A one-millisecond timer cannot guarantee observation of a short peak. Independent resource checks returned HTTP 404 for all five original Cloud Run services and revisions, the VM and its boot disk. [Cloud Run audit](evidence/cloud-audit.json) · [Cloud Run deletion receipts](evidence/cloud-deletion.json) · [GCE audit](evidence/gce/audit.json) · [GCE deletion receipts](evidence/gce/independent-deletion.json)

## Protocol

Can one clock estimate ordinary native CPU time for all four managed runtimes on a fresh five-worker Cloud Run cohort? This study fixes the model, machine allocation, inputs, binaries, trial order and acceptance threshold before allocating any services. The native reference is a fresh private Compute Engine n2d-standard-4 on AMD Milan in asia-northeast3-a with SMT disabled, pinned to CPU 1. Both environments use the same registered Aonohako image and runtime payload.

The primary clock scales each observation's wait4 user and system CPU by the worker's common calibration factor. The factor is the median of 24 ratios of previously recorded standardized GCE control medians to three-run Cloud Run control medians. Controls run before the targets. Neither the problem nor the runtime selects a coefficient. Cloud Run disables transparent huge pages and sets the PyPy nursery to 4 MiB. GCE target runs inherit ordinary settings. Each observation starts a new process and checks its output digest.

The primary correction subtracts the lesser of scaled system CPU and a first-touch charge. The page count is the lesser of raw wait4 minor faults and sampled peak private resident pages of the process leader. The guest approximates private residency with Linux statm resident minus shared, samples every millisecond, and records count and maximum observed gap. The fixed price is 13,852,773 / 9,344 ns per 4 KiB page, measured on an independent pinned GCE boot. A missing sample makes that target's primary estimate unavailable. Sampling can miss short-lived peaks and the statm fields depend on the kernel's accounting.

For each target take the median of three corrected times per worker, then the second-smallest of all five medians. Compare this against the median of seven ordinary GCE executions. Compute the same summaries for uncorrected scaled CPU and for the previous correction using total wait4 peak RSS. Report every target and the maximum absolute relative error. Passing requires every primary estimate to lie within 30% inclusive. Unsupported workers and missing observations cannot certify the clock. Zero replacement workers are enrolled.

Sixteen regression targets cover subset sum, Euler walks and two IOI Dreaming inputs across JVM, Erlang/OTP, PyPy and Node.js. The other eight submissions solve overlapping KMP and longest common subsequence at a shared lite tier on all four runtimes. These two problems were held out of the previous page-model evaluations. Their expected outputs come from the independent contest-suite reference. This is a single-host reference and a five-worker cohort. It tests accuracy of an offline native CPU estimator. It does not exercise live time-limit enforcement.

[Earlier page-price trial](https://github.com/seo-rii/durante/pull/180) · [Contest corpus](https://github.com/seo-rii/durante/pull/181) · [Standardized clock baseline](https://github.com/seo-rii/aonohako/pull/280)


## Replay

From this directory run `python3 score.py` with Python 3.11 or newer. The output reproduces `results.json` from the six stored journals, checks their hashes and ordered trials, and verifies the frozen executable, input, output, host and cleanup identities. Run `python3 -m unittest discover` on Linux for the sampler and scorer regressions.
