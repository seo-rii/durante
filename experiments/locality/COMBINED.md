# Direct comparison of two clients on the device study

The combined candidate got **222/234** agreed solution orders right,
matching the count for the first CPU readings. The size of the speed
difference was harder to reproduce. On the full set the candidate got
**150/240** ratios within a factor of 1.30, versus 229/240 for the CPU.
The methods can also disagree on which cases they get right.

## Experiment

Replay the [paired measurements](device-combined.json.gz) from the
Durante root with the following commands.

```sh
python3 -B -m experiments.locality.device_combined
python3 -B -m unittest experiments.locality.test_device_combined
```

[device_combined.py](device_combined.py) verifies the registered archive,
inputs, outputs, observation order and counters before replay. The two
untagged GCC 14 clients are `CONTROL` and `COMBINED` in
[walk_measure.py](walk_measure.py). The candidate changes the sampling
of load dependencies, branch histories and issue costs. Both use the
same original v15 model and prices. Neither binary has the provenance
required to become a worker client through this comparison.

* Use all 480 ELF/input combinations from the [device study](DEVICE.md).
  The five groups contribute 256 original, 64 longer GCC, 64 longer
  Clang, 32 window and 64 Rust memory cases.
* Run each client directly with the live clock, REP accounting and ASLR
  on CPU 1. Alternate which runs first on each successive case. Reverse
  both the input order and the client order per input on the second
  pass. This gives 1,920 measured launches. Recompute each prediction
  from the counters and require agreement down to the nanosecond.
* Compare one prediction per pass against the earlier direct native
  runs on CPU 0 for the forward pass and CPU 2 for the reverse pass.
  Reserve the first of 16 native readings on each core. Use the median
  of the other 15 as the target for both the first CPU reading and
  each client. No prediction uses the measured client CPU duration.
* Reuse the earlier native worker verdicts to check time limits.
  The two new passes run outside the worker. Even the control can
  differ slightly from ordinary worker estimates in the original study.

This is a development comparison on one EPYC 7B12 machine. The inputs
were already known during development. Cores share resources and other
jobs can affect timings. Across 960 launches per client, child CPU time
was 190.733 s for the control and 191.367 s for the candidate (+0.33%).
Summed wall time was 201.349 and 200.167 s (−0.59%). These small
differences do not establish a repeatable speed change.

## Order and ratio

For order, keep non-tied winners that agree across the two later native
medians. Require a correct prediction on both passes. Retain all pairs
for ratios and require the larger of predicted / native and native /
predicted to be ≤ 1.30 on both passes.

| Comparison | First CPU order | Control order | Combined order | First CPU ratio | Control ratio | Combined ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Solutions | 222/234 | 212/234 | 222/234 | 229/240 | 145/240 | 150/240 |
| Adjacent sizes or window widths | 344/357 | 353/357 | 353/357 | 339/360 | 347/360 | 351/360 |
| Distributions | 187/221 | 170/221 | 178/221 | 229/240 | 196/240 | 206/240 |

For solution pairs, distinguish a slowdown in either direction from
a pair closer than the cutoff. Drop disagreements between the two
reference classifications from both denominators. A detection requires
the correct slower solution and at least the stated factor on both passes.

| Threshold | First CPU detected | Control detected | Combined detected | First CPU below | Control below | Combined below |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.5× | 117/128 | 108/128 | 111/128 | 91/101 | 80/101 | 80/101 |
| 2× | 64/65 | 61/65 | 59/65 | 163/168 | 147/168 | 147/168 |
| 4× | 23/24 | 10/24 | 12/24 | 210/212 | 209/212 | 209/212 |

At 2× the candidate gained all four shuffled cycle walks but lost six
matrix products, both distributions at widths 256, 384 and 512. For the
512 dense case the native transposed / column-read ratios were 0.183
and 0.200. Control estimates gave 0.348 in both passes, combined 0.589
and 0.588. In the forward pass the column-read estimate stayed near
95.5 ms while the transposed estimate rose from 33.3 to 56.2 ms.
All three picked the faster program correctly.

## Native deadlines

Use worker votes at 2, 4, 8, 16, 32, 64, 128 and 256 ms. Hold out the
first vote on each core and require all four remaining votes to agree.
A predicted time equal to the deadline finishes. For a two-sided
bracket, require the estimate to exceed the highest agreed timeout
limit and stay at or below the lowest agreed finish limit. The CPU
columns report the held-out first votes. Client columns list the
forward and reverse passes in order.

| Test | CPU 2 | CPU 0 | Control | Combined |
| --- | ---: | ---: | ---: | ---: |
| Individual decisions, 3,676 of 3,840 agreed | 3,659 | 3,652 | 3,550 / 3,551 | 3,561 / 3,561 |
| Both bracket ends, 450 cases | 434 | 427 | 344 / 345 | 350 / 350 |
| Exactly one finisher, 151 limits | 141 | 137 | 98 / 98 | 108 / 108 |
| Every separating limit correct for a pair, 110 pairs | 100 | 96 | 61 / 61 | 69 / 69 |

In each pass the candidate let both through on 36 of the 151 separating
limits and timed out both on seven. It never inverted the two verdicts.
The high aggregate agreement is therefore compatible with missing
many of the deadlines that actually distinguish two solutions.
