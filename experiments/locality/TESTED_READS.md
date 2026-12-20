# Reading two values before a zero test

The [saved register comparison](SAVED_UPDATES.md)
missed five submission timeouts on return intervals. The loop
loads the last two visit times and branches on whether an older
visit exists. The stores occur in another block. An observer that
requires both reads and stores in the same block misses this case.

## Scope of the diagnostic

The two problems have already been examined. Use all 64 inputs to
test the explanation, including the subset sum controls. This
comparison cannot establish accuracy on new problems. The direct
clients have no worker installation receipt.

Keep the price table, distance bands, clock and branch callback
fixed. The [experimental patch](probe/tested-reads.patch) looks
for two computed integer reads before a test for zero. It can use
an address that remains live at the branch or save a shared index
before the second read overwrites it. No price depends on the
input, program name or code location.

| Return interval build | Address information available to the callback |
| --- | --- |
| GCC columns | Both array addresses |
| GCC records | One record base for both adjacent fields |
| Rust columns | Second array address from the saved index and surviving base |
| Rust records | Existing observation at block entry. No new match |

A match alone does not imply a delay. The existing callback
checks recent addresses and repeated long strides. It may charge
the second stream if the addresses differ by at least 64 bytes.

## Comparison

Run the saved client and the patched client twice per input on
each of CPUs 0 and 2. Reverse the order across CPUs. Include four
native controls before each group and four after it. Require the
registered output in every run. Use the two complete sets of
worker votes from the original experiment for decisions. Compare
the first recording, the second and the eight votes together,
keeping a timeout only if the same input times out throughout.
Report submission errors, individual input errors, the number
within a factor of 1.30, the 95th percentile and metering CPU time.
Check every newly introduced stable error.

## Results

**Only one of the two corrected submissions identified a confirmed
late input.** Of 64 submission limits, 27 had at least one input
that timed out on all eight held-out native votes. The saved client
found 22. The patch predicted 24 submission timeouts. Only 23 of
those predictions included at least one of the confirmed inputs.
All four predictions agreed on those counts.

* At 8 ms on Rust columns, four inputs timed out on all eight
  native votes. All four now exceeded the estimate threshold.
* At 16 ms on GCC columns, the hot input with 524,288 objects
  timed out on all eight votes. The new estimate was 11.51 ms.
  The submission changed because the uniform input crossed the
  limit at 16.11 ms. Its native votes were mixed in both recordings.
* At 16 ms the patch still missed the timeouts on GCC records,
  Rust columns and Rust records.

| Native votes per input | Saved submission errors | Patched submission errors | Saved input errors | Patched input errors |
| --- | ---: | ---: | ---: | ---: |
| Original four | 5 / 64 | 3 / 64 | 22 / 496 | 14 / 496 |
| Second four | 5 / 64 | 3 / 64 | 25 / 501 | 17 / 501 |
| All eight | 5 / 64 | 3 / 64 | 22 / 490 | 14 / 490 |

All eight input corrections were on return intervals at 8 ms.
No settled decision regressed. On the first native recording the
number of estimates within a factor of 1.30 on both CPUs rose
from 36 to 40 of 64. The 95th percentile error factor fell from
2.289 to 1.890. On subset sums both versions placed 27 of 32
inputs within that range. Both ordered all 12 clear method pairs
correctly across the two problems.

The 256 metered launches per client used 24.193 and 24.376 CPU
seconds. The patch cost 0.77% more on CPU 0 and 0.74% more on
CPU 2. Compare the clients within this run. Host load changed
between experiments. Keep this patch experimental. These two
problems establish neither a speed gain nor transfer to other
programs.

## Replay

Run from the repository root. The JSON includes both recordings,
the pooled decisions and the inputs behind each unmatched timeout.
Within `timeout_inputs`, `mixed_only` means there is at least one
predicted late input with mixed votes and none with confirmed
timeouts. `passing_only` means every predicted late input passed
unanimously. Run positions start at zero.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_timeout_inputs \
    experiments.locality.test_trial_tested_reads
python3 -B -m experiments.locality.trial_tested_reads > tested.json
```

For a fresh comparison build the Release client from
[1292f1e](https://github.com/seo-rii/durante/commit/1292f1ecd1a7cd7324e120b598bbfa41572b76db)
and a second copy with the patch applied at the repository root.
Use the [same runtime](V15R1.md#reproduce-the-installation-and-schedules)
and two paths of equal length after resolving symlinks. The
[capture command](trial_tested_reads.py) verifies the client
digests, runtime, inputs, outputs and order. Use new output paths.

```sh
for cpu in 0 2
do
  taskset -c "$cpu" python3 -B -m experiments.locality.trial_tested_reads \
    --cpu "$cpu" --drrun "$DRRUN" --base "$SAVED" --plus "$TESTED" \
    --capture "tested-pair-cpu$cpu.json.gz"
done
```
