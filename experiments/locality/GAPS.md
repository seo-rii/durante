# How much faster?

A correct order can hide a wrong estimate of the speedup. And a
pair of nearly equal programs can look very different to a meter.
Use the same input registrations, compilers, prices, and first-launch
rule as the [worker comparisons](TRIALS.md).

```sh
python3 -B -m experiments.locality.trial_installed --all --gaps > gaps.json
```

The [gap report](trial_gaps.py) keeps three kinds of pairs separate.

* **Methods** use the same input and compiler with two algorithms.
* **Changes** run the same build on different inputs.
* **Builds** change compiler and language while holding the input and
  method fixed. Differences in generated code can change the ranking.

## Counting rules

At the largest registered deadline for each batch, take the mean
of the two later native timings on each CPU. Both CPUs must name the
same strictly faster side and both ratios must reach the specified
minimum. An exact tie on either CPU stays out of the order count,
including the 1.00× row. Keep both observations of every clock in
their original CPU positions. No best-of-two selection is made.

* **Ordered** means that the clock picked the same side on both CPUs.
* **Separated** also requires the clock to reach that same minimum
  ratio on both CPUs.
* **Reversed** means that both readings picked the other side by at
  least this factor. A mixed prediction can fail to be ordered without
  counting as a reversal.
* **Overstatement** uses a different denominator. When both native
  ratios lie within 1.10×, count cases where the two first readings
  agree that one side is at least 1.50× faster. This includes exact
  native ties and excludes a large difference on only one CPU.

The 1.00× through 2.00× rows overlap. The near-tie denominator also
overlaps some order comparisons. Never sum rows to count evidence.

For an example of a cutoff effect, consider the [increasing
subsequence study](TAILS.md). On the largest shuffled input the later
worker readings gave GCC binary search 54.26 and 55.68 ms and the
Fenwick tree 39.66 and 44.69 ms. The smaller speed difference was
about 1.246×. Recurrence reversed this order, so it loses a comparison
at 1.10× but the pair drops out at 1.25×. These thresholds affect
reporting only. The meter gets no information about them.
