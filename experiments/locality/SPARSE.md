# A worker clock for sparsely sampled memory

The [installed v15r1 worker](V15R1.md) collects the same counters on
every problem. On some inputs it observes an address at very few sample
points, yet many of those addresses reach a new region. We tested a
single correction for the work between those observations. This is an
offline comparison. The public worker clock and the native judge remain
unchanged.

## Frozen rule

[trial_sparse.py](trial_sparse.py) evaluates one report at a time.
Let B, A and R count sampled blocks, addresses and region insertions.
Let P be the pressure counter plus 32 times the load delay counter.
The extra term, expressed in instruction charges, is

```text
R/A × R/(R+64) × min((B-A)/A, 63) × 128B/(128B+P)
```

Use zero when R is zero. The first two factors give less weight to reused
regions and small footprints. The third caps the number of unobserved
samples per address. The last reduces the correction where pressure
already accounts for stalls. Each input gets exactly the same calculation.

Split the original pressure charge in proportion to the branch-pair count
divided by B. Take the integer floor for the branch share. Excess, load
delay and the original time rounding stay in the remaining charge.
The first five terms therefore sum to the ordinary estimate in ticks.
Round down the extra term once, then round the final sum up to a whole
nanosecond. The frozen coefficients are in millionths.

| Launch | Instructions | Branch share | Other pressure | Remainder | Extra term |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,581,672 | 2,063,451 | 832,886 | 1,237,249 | 1,063,620 | 158,257 |

## Calibration and limitations

Use the first installed report on each CPU, averaged across CPUs.
The target is the mean of the four later native times at the largest
deadline. Keep only completed same-language method pairs in the fit.
Every case still participates in the deadline comparison. Fit log time
and log method ratio with a smooth robust loss at scale 0.25, double
weight on the ratio and a unit quadratic penalty around the original
charges with zero extra cost. Each batch's total weight grows with
the square root of its case count. No deadline votes, compiler, problem,
input label, executable identity or metered CPU times enter prediction.

We tried multiple feature sets and weighting rules on the historical
data. This table shows a development comparison. Each of 24 fits holds
out a whole batch, but the historical results influenced the design of
the candidate. Both clocks use the same 6,640 archived reports and the
same native votes. Each score uses the first report on each CPU.

| Held-out score | Public clock | Candidate |
| --- | ---: | ---: |
| Times within 1.30× on both CPUs out of 1,660 | 1,077 | 1,095 |
| Median error factor | 1.219 | 1.211 |
| 95th percentile | 1.851 | 1.837 |
| Worst factor | 9.43 | 5.63 |
| Method ratios within 1.30× out of 830 | 584 | 584 |
| Clear method orders correct out of 446 | 441 | 441 |
| Missed timeouts per CPU | 86 | 80 |
| False timeouts per CPU | 128 | 122 |
| Submissions correct out of 1,698 | 1,651 | 1,651 |
| Exact passing sets out of 71 split deadlines | 51 | 53 |

Of 12,894 settled deadlines per CPU, 21 errors were corrected and nine
new errors appeared. The Rust trie on 262,144 wide keys moved from
19.729 to 33.081 ms on CPU 0 against 186.084 ms native. The 64 ms
decision is still wrong. It moved inside the factor-of-two band around
the limit. Zero errors outside that band is therefore partly a change
in which decisions count.

## Prospective check

Before timing the new problems, freeze the six coefficients above,
the public [worker clock](worker_clock.py) and request fingerprint
`e5c741768c70dd686f098892ca474a0fc3826871ea9e240f7c2226ce8143d372`.
Use the same v15r1 worker to run the graph, convex hull and run-length
programs. Compare both clocks on all 72 cases, both CPUs and the
unchanged 2 through 256 ms grid. Check timing error, clear method
orders, missed and false timeouts, whole submissions and passing sets.
Report the three earlier transfer problems separately. Keep both sets
outside calibration. An improvement on the historical table alone
does not justify replacing the public estimate.

The [completed check](PROSPECTIVE.md) found the same six missed and
three false timeouts per CPU with both clocks. Keep the public clock.

From the Durante root, reproduce the historical comparison with

```sh
OPENBLAS_NUM_THREADS=1 PYTHONPATH=.:tests python3 -B -m experiments.locality.trial_sparse
```
