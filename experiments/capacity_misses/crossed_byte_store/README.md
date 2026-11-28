# Can the same operand-byte and store-repeat prices time coin change and edit distance?

The preregistered fit assigned **zero** to operand bytes. It predicted six of ten held-out solver/reference time ratios within ±20% on each independent Milan guest, the same as the instruction-plus-store-repeat control. It also made the same verdict decisions at all 100 tested guest/input/deadline combinations. [Frozen protocol](https://github.com/seo-rii/durante/commit/b71684b58e23bea7ebf8cd7456631ce1651d8e9d) · [All prices, measurements and decisions](results.json)

| Model | Median absolute relative error, primary / repeat | Within ±20%, primary / repeat | False accepts, primary / repeat | False timeouts, primary / repeat |
| --- | ---: | ---: | ---: | ---: |
| Instructions + REP bytes (W) | 30.39% / 30.69% | 4/10 / 4/10 | 6 / 6 | 4 / 4 |
| W + store repeats (R) | 16.63% / 16.45% | 6/10 / 6/10 | 4 / 4 | 4 / 4 |
| W + operand bytes (B) | 30.39% / 30.69% | 4/10 / 4/10 | 6 / 6 | 4 / 4 |
| W + B + R | 16.65% / 16.47% | 6/10 / 6/10 | 4 / 4 | 4 / 4 |

The validation cases cover two fresh denomination systems and two orientations of a new edit-distance input. Native repetitions straddled the relative deadline in two primary cells and four repeat cells. These cells are reported separately. Each family uses its own reference implementation. The coin accumulator and the one-row and antidiagonal edit solvers were excluded from fitting.

## A verdict that these counters cannot reproduce

For the full-table edit solver, the ratio to the two-row solver at either orientation is at most **1.2180** in every recorded feature: instruction-plus-REP work, the static latency bound, total operand bytes, repeated store destinations and a common intercept. With nonnegative prices, the ratio of two positive scores is a weighted average of those coordinate ratios. At a 1.25× limit, any such clock must issue AC. The smallest observed native ratio across all four boot/orientation combinations was **1.4402**. All 100 native pairings in these four cells exceed 1.25×. The exact ceiling and the observed native endpoint for each cell are in the post hoc section of the replay. [Raw primary data](evidence/primary.tar.gz) · [Raw repeat data](evidence/repeat.tar.gz)

For comparison, the post hoc score W + 4.52 B + 77 R places all **20 of 20** held-out median ratios within ±20%, with worst errors of 19.9915% and 19.9992%. These prices were chosen after examining both held-out boots. The same score necessarily gives the wrong verdict in the four full-table cells above. A fit to elapsed times and a reliable decision near a deadline are distinct requirements.

## Training and measurement

The calibration guest supplied two ratios of native median CPU times. The first compares amount-first and coin-first minimum change at target 524,309 with six powers of three. The second compares full-table and two-row edit distance on the 3,072-by-5,120 input from the earlier public study. Each training residual is the alternative score minus the measured native ratio times the reference score, divided by reference W. Replay enumerates both nonnegative axes, the origin and the feasible unconstrained intersection, and compares their squared losses exactly. For the edit training pair, native time grew by 1.435×, W by 1.024× and B by 1.219×. The zero fitted price describes this stated loss function. It does not establish that memory traffic has no cost. [Coin registration](https://github.com/seo-rii/durante/commit/9d77dabb2b72b57bdd65fa64154ab037d13fe177) · [Edit-distance binaries and oracle](https://github.com/seo-rii/aonohako/pull/193)

Validation used target 1,310,729 with powers of 4 or 9 and two orientations of strings of lengths 2,560 and 4,608. Each of 18 executable/input pairs ran five times natively, twice with the store-repeat diagnostic and twice with the latency/operand-byte diagnostic. The second guest reversed the schedule. Both ran on CPU 1 with one hardware thread per core. Native time includes child user and system CPU. The five relative deadlines use all pairings of native observations on the same boot. These are simulated decisions on complete runs. Both VMs, boot disks and temporary keys were removed. [Input and ELF identities](frozen.json) · [Cleanup](evidence/cloud.json)

## Replay

Run in this directory with Python 3.11 and the repository's NumPy study environment.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

The optional payload check verifies all guest artifacts. To regenerate the archive, use the two corresponding registered input archives and the exact edit-distance generator identified above. Use a fresh archive path.

```sh
python3 -B prepare.py /path/to/coin-latency-payload.tar.gz /path/to/edit-overlay.tar.gz /path/to/gce-v13-edit-distance/prepare.py /tmp/crossed-study.tar.gz
python3 -B replay.py --verify --payload /tmp/crossed-study.tar.gz
```
