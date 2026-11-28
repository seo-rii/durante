# Does the static latency bound improve the repeated-store clock?

Replacing the instruction baseline with Durante's static latency bound provided almost no new information on these three coin-change executables. On both pinned AMD Milan guests the latency-plus-reuse prediction was within 20% of native on **3 of 7** held-out solver/input ratios. It overestimated the independently compiled accumulator by **45–63%**. The predeclared accuracy criterion failed. [Registered design](https://github.com/seo-rii/durante/commit/9d77dabb2b72b57bdd65fa64154ab037d13fe177) · [Full numerical results](results.json)

| Baseline or candidate | Primary median absolute error | Repeat median absolute error | Within ±20% per boot |
| --- | ---: | ---: | ---: |
| Basic work W | 45.500% | 51.674% | 0/7 |
| Static latency L | 45.502% | 51.675% | 0/7 |
| W plus repeated stores | 45.490% | 51.664% | 3/7 |
| L plus repeated stores | 45.492% | 51.666% | 3/7 |

| Input and held-out alternative | Primary L+R relative error | Repeat L+R relative error |
| --- | ---: | ---: |
| Training input, accumulator | +61.2% | +56.4% |
| Larger base 3, original amount-first | −16.4% | −15.1% |
| Larger base 3, accumulator | +60.5% | +63.5% |
| New base 7, original amount-first | −17.1% | −18.1% |
| New base 7, accumulator | +54.8% | +51.7% |
| New base 13, original amount-first | −17.3% | −13.9% |
| New base 13, accumulator | +45.5% | +54.1% |

Each error compares the predicted solver/coin-first score ratio with the ratio of the two medians from five native runs per executable on the same guest. The column labels use L+R for latency units plus a fixed fitted price per repeated store destination. The new inputs use six powers of 7 or 13 and a target of 1,048,583. One base-3 input at target 524,309 supplied the primary training medians; the second base-3 input has target 2,097,169. The entire accumulator implementation stayed outside the fit.

## Why the two baselines agree

On each of the 12 executable/input combinations, measured latency units were exactly **four times the instruction count plus a small constant**. For the three programs the constant was identical at each input, 140 on the two base-3 inputs and 60 on the two new inputs. REP bytes were 1,984 throughout. The shipped estimator's issue floor charges four sixteenths of a cycle per instruction, with an additional recurrence check only for a conditional branch back to its basic block head. The original amount-first denomination loop crosses multiple basic blocks. The measured difference above the issue floor was too small to distinguish these dynamic-programming costs. [Estimator](../../../client/latency_bound.h) · [Disassembly of the compiler control](https://github.com/seo-rii/durante/pull/144)

The operand-byte counter gave different relative measurements. Across the four inputs its amount-first/coin-first ratio ranged from 1.314 to 1.335. The accumulator/coin-first ratio ranged from 0.737 to 0.764. The published nonnegative C++ latency/operand-byte fit gives the bytes exactly zero weight, hence its relative baseline coincides with L. This experiment retains the byte counts and provides no independent validation of a newly fitted byte price. [Published coefficients](../../qualified_batch_features/results.json)

## Fit and measurement

W is application instructions counted at basic block entries plus REP bytes. L is the static latency bound in sixteenths of a cycle. R counts consecutive visits to an eligible store instruction that write the same destination. For each baseline X independently, the two original primary training medians fix p so that the ratio of X+pR reproduces the amount-first/coin-first native ratio. R is charged on both sides. Each positive price is transferred unchanged to both guests. The trained amount-first pair is excluded on both guests. All other pairs, including the training input's accumulator, remain in the score. [Frozen inputs and modes](protocol.json) · [Repeated-store diagnostic](https://github.com/seo-rii/durante/pull/145)

Each boot ran 12 cases five times natively and twice each with the plain-work-plus-reuse collector and the latency-plus-operand-byte collector, giving 216 trials. Both configurations produced the same instruction and REP counts. The optional counters come from distinct complete executions on the same CPU pin. Every application output and process record is archived or matched to its registered hash. Native time includes process startup, CPU used in the kernel and userspace, and all input and output. The latency/operand-byte mode consumed 43.9–101.8 times each case's native median across both boots. The relative verdicts in the results use all 25 pairs of native timings with inclusive reference factors of 1, 1.5, 2 and 3. [Raw primary](evidence/primary.tar.gz) · [Raw repeat](evidence/repeat.tar.gz) · [Resource and teardown receipts](evidence/cloud.json)

## Replay

From this directory run the following with the repository's capacity-miss Python dependencies.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

To rebuild the guest archive, give the packager the registered archive from the repeated-store experiment. The workload uses identical original executables, accumulator, two collector binaries and guest runtime. The optional payload argument validates every archived member.

```sh
python3 -B prepare.py /path/to/coin-reuse-registered.tar.gz /tmp/latency-reuse.tar.gz
python3 -B replay.py --verify --payload /tmp/latency-reuse.tar.gz
```
