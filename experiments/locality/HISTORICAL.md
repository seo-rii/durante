# Replaying earlier Milan cases on a direct client

Does a candidate preserve the historical CPU decisions? On these
registrations the control and `COMBINED` both matched **624 of 624**
unanimous deadline labels on each of two passes. This is a regression
check. The [native votes and timing samples](README.md) are reused,
and none of these launches supplies a new native label.

## Comparison

Use the same 654 distinct ELF and stdin pairs. The first 255 have
registered deadlines. The remaining 399 have native timing samples.
The [replay](device_historical.py) verifies the [original worker
inputs](refit_check.py), joins the [transfer registrations](transfer_replay.py)
in their original order and checks the digest of the combined list.
The transfer registrations contain older direct observations. For the
worker column the replay uses the verified [worker reports](transfer-replay.json.gz)
for these 239 cases, along with the first archived worker pass for the
other 415 cases.

The two new passes use the untagged GCC 14 builds `CONTROL` and `COMBINED`
from [walk_measure.py](walk_measure.py) with the same frozen prices.
Run on CPU 3 with an 8 MiB capture bound and the live clock. Process
the registrations in order on the first pass, in reverse on the second.
Run the clients consecutively for each case, alternating the first
client by index and reversing it on the next pass. The [benchmark
harness](benchmark.py) checked completion, report eligibility, clock
agreement and the digest of the solver's stdout. An intentionally wrong
solver must reproduce its registered stdout, which can differ from the
judge's oracle.

The [archive](device-historical.json.gz) stores both passes in
registration order. It contains the registration digest, client and
driver hashes, model identity, affinity, capture bound, case names,
raw counters and timings. The [checks](test_device_historical.py)
pin the parsed archive and verify all 2,616 observations by case and
index. The output comparison and actual launch order are acquisition
checks. The compact records do not retain a second copy of stdout,
the executable or a chronological event log. Running the replay
loads no guest programs.

## Deadline results

The 662 requests correspond to 636 distinct executable, input and
deadline combinations. Group the native votes across repeated requests
and output oracles. Exclude the 12 combinations with split votes.
One executable and input pair had only split votes. A strict timeout
means the estimated nanoseconds exceed the limit in milliseconds times
1,000,000. Equality finishes. The [deadline scorer](refit_check.py)
found 249 timeouts and 375 finishes. Both direct clients and the worker
got all of them right. This check uses terminal counts and cannot show
when an online meter would stop a process.

## Time estimates

Use the first recorded estimate for each pass separately. For a hit,
require the estimate to be within ±30% of each registered primary
and peer median, including the endpoints. Score single-boot groups
on their primary median alone. The extra readings for two radix pairs on
a third boot belong to a separate check in the transfer study. This band
differs from the symmetric factor in the [four-build studies](TRIALS.md).

| Timing group | Boots used | Archived worker | Direct control, each pass | Direct candidate, each pass |
| --- | ---: | ---: | ---: | ---: |
| Seeded programs | 1 | 160/160 | 160/160 | 160/160 |
| Order, relaxation and radix | 2 | 9/14 | 9/14 | 9/14 |
| Known binaries on new inputs | 1 | 3/3 | 3/3 | 3/3 |
| Capacity, layout and reference clock | 2 | 33/35 | 33/35 | 33/35 |
| Shapes, inventories, sizes and widths | 2 | 173/187 | 172/187 | 172/187 |

Exactly one case changed band membership from the archived worker to
each direct run. For `frontier_locality_clock/locality-narrow-forward-x11/frontier`
the medians were 3,395,000 and 3,506,000 ns. The worker estimate was
2,476,594 ns. All four direct estimates were 2,453,643 ns, just 557 ns
below the second boot's lower bound. Both arms show this change, so
the comparison provides no evidence that the altered client caused it.
A larger miss remains in the same group. For `coin_scale/low/coin-first`
both direct clients predicted 1,536,896 ns against a second median of
676,000 ns.

## Drift and execution cost

The largest shift between clients on both passes was a 6.70% reduction
on `gce-v13-inversions-203/radix-ties` from 67,656,023 to 63,121,464 ns.
Three cases on the first pass and six on the second shifted by more
than 1% relative to their control. For the same build across passes,
two control and four candidate estimates moved by more than 1%.
These shifts stayed on the same side of the scored deadlines and
timing bands.

Total child CPU cost across 1,308 executions per arm rose from
152.338 s to 155.300 s (+1.94%). The median paired ratio was 1.015
and 763 of 1,308 candidate executions consumed more CPU. These costs
include launching and instrumenting the guest. They never enter
the estimator.

From the repository root, run

```sh
python3 -B -m experiments.locality.device_historical
python3 -B -m unittest experiments.locality.test_device_historical
```

Use `registered_score()` to verify the frozen archive. For a new
development capture with the same schema, call
`score(data, expected_altered_sha, cpu=3)` with an independently
verified client digest and the capture CPU. This path validates the
shape and identities but has no prior digest of the new observations.
