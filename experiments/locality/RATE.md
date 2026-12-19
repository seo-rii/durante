# How much would one change of clock speed help?

[Address](ADDRESS.md) emits a time estimate on a fixed device.
If our worker simply runs at a different speed, a single multiplier
on all estimates should recover much of the gap. This is an offline
comparison. It changes neither the device clock nor any worker verdict.

```sh
python3 -B -m experiments.locality.trial_rate --address > rate.json
python3 -B -m experiments.locality.trial_rate --layout > layout-rate.json
python3 -B -m experiments.locality.trial_rate --traversal > traversal-rate.json
python3 -B -m unittest experiments.locality.test_trial_rate
```

## Set the rate once

Use only the original [transfer batch](TRIAL_LIMITS.md) for the
conversion. Of its 360 registered build and input cases, 248 can be
sent to the worker without changing the input bytes. A duration
requires all three native executions on **each** CPU to finish at
the batch's highest deadline.

For each eligible case and CPU, take the mean of native worker
readings two and three at that deadline. Divide by the first
device estimate on that CPU. Take the median of the two ratios
for that case, then the median across cases. Each completed case
therefore contributes once, irrespective of duration or how many
limits it passes. The `calibration` object reports this ratio as
an exact numerator and denominator and also displays it as a decimal.
The [older local factor](crossover_replay.py) from 48 historical
inputs belongs to a different meter. It is independent of this test.

## Evaluate on disjoint programs

The [reader](trial_rate.py) rejects a repeated problem or an
executable shared with calibration. Each evaluation uses the same
ratio on both CPUs, every build, every input and every deadline.
The worker's first vote supplies a native baseline. The `plus`
and `scaled` entries use the same first device reading, respectively
before and after conversion. Neither schedule gets a retry.

* `held_out` pools all worker batches except transfer. `late` pools
  only the batches first measured with the selected client. The
  `late_batches` list identifies them. For Traversal they are
  `searches` and `workloads`, for Layout `scans` and for Address
  `structures`. They also contribute to `held_out`. The `batches`
  object gives the individual totals.
* `absolute` scores the worse of the two CPU error factors for
  each completed case. A hit in `within["130"]` requires each
  prediction to be within a factor of 1.30 of that CPU's later mean.
  These checks use exact fractions, even below one nanosecond.
* `decisions` keeps all inputs, including any censored at the
  longest limit. Score a case and limit only if the four later
  native votes agree. A time equal to the limit passes. Rounding up
  to integer nanoseconds only for this check preserves that boundary.
  Among `separated` pairs, exactly one method passed for the same
  input, compiler and deadline. A `winners` hit gets both right.

The evaluation holds out the programs from **rate selection**.
Many of them informed the meter's design. A constant multiplier
preserves relative speed and ties. It cannot correct a reversal,
or account for an extra fixed cost paid at process startup.
