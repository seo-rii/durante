# Do bounds checks hide a dependent load?

The [scaled-index study](INDEXED_STREAM.md) saw a repeated correction
in one C++ loop. A Rust implementation of the same algorithm still
underestimated the duration of a random lookup. Two bounds checks
put the initial key, the dependent load and the resulting store in
three different basic blocks.

The new client can recognize this path from the existing samples.
Require both fallthrough edges, the store's back edge, a one-element
advance and stable bases. The second load must index the store.
Only that load can incur a wait, using the existing line, page and
distance rules. No changes to the worker, sampling period, frozen
coefficients or deadline conversion are part of this comparison.

## Development results

The previous 64 cases are now development data. The
[direct comparison](trial_checked_pairs.py) uses the indexed library
from `2506e48b` and the guarded library. On CPUs 4 and 6, use reversed
orders, ABBA and BAAB, with four native controls on each side.
Keep the original worker recordings on CPUs 0 and 2. Their installed
meter and both native rounds are identical to the previous study.

Each denominator below counts only decisions with a unanimous pooled
native reference. Count an error when all four direct estimates
disagree with that reference. Show splits separately. A submission
times out if any of its inputs exceeds the limit.

| Grid and decision | Settled | Installed errors | Indexed errors | Guarded errors | Direct splits, indexed / guarded |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original input and limit | 485 | 17 | 15 | 11 | 1 / 0 |
| Original submission and limit | 56 | 3 | 2 | 1 | 0 / 0 |
| Intermediate input and limit | 250 | 20 | 16 | 13 | 0 / 0 |
| Intermediate submission and limit | 32 | 9 | 6 | 3 | 0 / 0 |

All four corrected submission decisions concern **one** Rust
implementation and the same input, `lastowner/rust-direct/2097152/uniform`.
Its mean estimates were 16.737 and 43.912 ms against a native mean
of 53.453 ms. The 32 ms decision and the 20, 24 and 28 ms decisions
changed in the right direction in both native rounds, with no
unanimous regression. The largest timing error is still 2.82×.

Total measured CPU time fell from 60.284 to 55.949 seconds across
the two orders. Only 36 of 64 cases were faster. System CPU time
alone fell from 40.861 to 36.572 seconds, accounting for almost
the entire difference. This run cannot establish a speedup.

## Independent comparison planned before collection

Use both [new workloads](trial_ids_steps.py) in full, irrespective of
whether the compiler emits the recognized loop. None of the eight
binaries or sixteen inputs occurs in the previous 2,754 cases.

* In `recentids`, answer interval membership queries in batches.
  Compare updating the last position through a dictionary with
  first mapping the request stream to identities. Use uniform and
  block-local request order.
* In `twostep`, compute total squared displacement in a functional
  graph by two reads per query or by precomputing the two-step
  successor. The direct query has no dependent store. Keep both
  local and unrestricted graphs as controls.

Use GCC and Rust for both methods at 16,384, 131,072, 524,288 and
2,097,152 elements. Retain all 64 cases. Keep the development
clients, two direct CPU orders and eight native controls per case
and CPU. Retain the target-ready server and installed v15r1 client.
For the new captures, run `capture_long.sh` with
`DURANTE_CAPTURE_STORAGE=disk` and a private disk-backed output
directory. Each capture gets its own writable directories for
`/tmp` and `/work`. Keep the root filesystem read-only and the
network disabled. Do not pool CPU costs across collections.

Record two native rounds on CPUs 0 and 2 for both grids. Use the
original 2, 4, 8, 16, 32, 64, 128 and 256 ms limits and the
[intermediate grid](trial_checked_windows.py) of 12, 20, 24 and
28 ms, with a separate 256 ms control. Include censored observations
as timeout votes and keep mixed references out of settled counts.

Report missed and false timeouts, splits, timing error and CPU cost.
Look for a submission corrected on both rounds by the same confirmed
late input, with no new stable errors. Count multiple deadlines on
one input as evidence from that one input. Keep failures and null
results. A result on these two programs cannot justify switching
the default judge.

## Results on the two new problems

**The guarded client changed no decisions relative to the indexed
client.** This held on both grids, in each native round and after
pooling. Neither direct client split its four estimates on any
settled decision. Every unanimous error missed a native timeout.

| Grid and decision | Settled | Mixed native | Installed errors | Indexed errors | Guarded errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original input and limit | 456 | 56 | 29 | 26 | 26 |
| Original submission and limit | 55 | 9 | 10 | 9 | 9 |
| Intermediate input and limit | 239 | 17 | 42 | 38 | 38 |
| Intermediate submission and limit | 32 | 0 | 22 | 19 | 19 |

Both experiments caught four timeouts the installed client missed
for `recentids/gcc-direct`. The same confirmed late input,
`2097152/uniform`, exceeded 20, 24, 28 and 32 ms in all four
estimates. Its mean estimate was 54.287 ms under either direct client
and 16.110 ms under the installed one. Its native means were 99.023
and 53.852 ms. This is independent evidence for the earlier indexed
lookup. It gives no additional support for the guarded path.

The median multiplicative error against the first native round was
1.55× for each direct client. Their worst errors were 11.66× and
11.68× on `recentids/rust-direct/2097152/uniform`. The guarded client
estimated 13.317 ms. The native means were 155.497 and 113.293 ms.
Differences between native recordings matter here. Even the repeat
mean exceeded the estimate by a factor of eight.

Scanning the eight registered binaries found no matching three-block
loop among 1,587,958 linearly decoded text instructions. The Rust
update illustrates why. Each of its two blocks starts by reloading
an array base from a stack slot, then reads a key, compares it and
branches. The first read of a key overwrites its base register.
The guarded path expects the base to be available at block entry.
The linear scan checked short backward conditional edges and could
miss other block boundaries.

Measured CPU time was 27.456 seconds for the indexed client and
27.544 seconds for the guarded client. The change was −2.21% on
CPU 4 and +2.86% on CPU 6, or +0.32% in total. Only 33 of 64 cases
were faster. This pair shows neither a speed gain nor a reason to
adopt the guarded client as the default.

## Replay

Run these commands from the repository root with NumPy installed.
Each group checks 6,144 original-grid native launches, 3,840 native
launches including the intermediate controls, 256 installed reports
and 1,536 direct launches. The latter include 1,024 native brackets
for cost comparisons. Only the worker recordings supply timeout votes.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_links_worker --ids-steps
python3 -B -m experiments.locality.trial_checked_results owner-span
python3 -B -m experiments.locality.trial_checked_results ids-steps
python3 -B -m unittest experiments.locality.test_trial_checked_pairs experiments.locality.test_trial_checked_results
```

The two direct recordings use the [indexed client](https://github.com/seo-rii/durante/commit/2506e48b241f9145f9f002196f33b486cebfdd3c)
and the [guarded client](https://github.com/seo-rii/durante/commit/1081e0d7bd7aaef159a5e69883b55428264afad3).
The [reader](trial_checked_pairs.py) checks both library hashes and
the input registration, CPU, order, expected outputs and timers.
