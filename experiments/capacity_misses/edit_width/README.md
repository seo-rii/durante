# Edit distance with matched cell width, arithmetic width and loop-carried state

On two CPU-pinned Milan guests, a full table of 16-bit distances took **2.03–2.19×** the time of a 32-bit table when both used the same 64-bit arithmetic and read the left neighbor from the table. Carrying that neighbor explicitly in the loop reduced the 16-bit/32-bit ratio to **1.06–1.09×**. The six matched builds used one C++20 source, one compiler and the same unsigned index type. The 16-bit, 64-bit-arithmetic, table-read build reproduced the earlier public solver **byte for byte**. [Matched source](matched.cpp) · [Frozen registration](https://github.com/seo-rii/durante/commit/7ac5f13625c2fd5cdaefcf2d0790cf61cc288387) · [Public solver and historical cutoffs](https://github.com/seo-rii/aonohako/pull/195)

| Native CPU median ratio | Range across three inputs and two guests |
| --- | ---: |
| Historical narrow solver / historical 32-bit solver | 2.332–2.554 |
| 16-bit / 32-bit cell, table read and 32-bit arithmetic | 2.017–2.181 |
| 16-bit / 32-bit cell, table read and 64-bit arithmetic | 2.030–2.189 |
| 64-bit / 32-bit arithmetic, 16-bit cell and table read | 0.995–1.008 |
| 64-bit / 32-bit arithmetic, 32-bit cell and table read | 0.988–1.018 |
| Table read / explicit carry, 16-bit cell and 64-bit arithmetic | 1.935–2.018 |
| Table read / explicit carry, 32-bit cell and 64-bit arithmetic | 0.988–1.006 |
| 16-bit / 32-bit cell, explicit carry and 64-bit arithmetic | 1.056–1.088 |

Each range spans six medians. For the 16-bit table-read versus explicit-carry comparison, even the fastest table-read run divided by the slowest carry run exceeded 1.879 on every input and boot. In the 32-bit case the observed ranges overlapped. The original public implementations also differed in other source details, so their first-row ratio is an anchor for interpreting the matched comparisons. [Exact medians, extrema and native readings](results.json)

## What changed in the hot loop

For each row, the table-read variant recovers the preceding column from the current row. The carry variant keeps the result of the minimum in an arithmetic-width variable and supplies it to the next iteration. Both write every output cell and still read the preceding row. On the registered 16-bit/64-bit executable the loop loads the previous word from the current row at address 0x4044ec and stores the new word at 0x404517. The carry executable stores the word at 0x404502 and uses the carried minimum in the following iteration. The 32-bit table-read builds also contain a current-row load. Both cell sizes and several instructions change together, so these results identify a width-dependent cost of the generated recurrence. They do not establish a hardware latency for a single instruction. [ELF identities](registration.json)

The five native runs of each 16-bit table-read and carry pair had the same median minor-fault count in every panel. The medians were 631 on the small input, 590 on the large input, and 741 on the new input, on both boots. The corresponding 32-bit medians were 704, 620 and 412. All native major-fault counts were zero. Faults count events across the whole child process, and the number of newly allocated bytes per event is not fixed. User CPU, system CPU and the individual fault deltas are archived. [Guest collector](guest.py) · [Primary raw receipts](evidence/primary.tar.gz) · [Repeat raw receipts](evidence/repeat.tar.gz)

## Time estimates and relative deadlines

For the matched table-read case at 64-bit arithmetic, the 16-bit solver's W (instructions + REP bytes) and L (static latency bound) were each approximately **0.989×** the 32-bit solver's counts. B (memory operand bytes) was **0.550–0.554×**. Every one of the 150 possible native pairings (five runs per solver per input per boot) exceeded **2.005×**. For these solvers, any score with nonnegative prices on W, L, B and a common nonnegative intercept gives the narrow solver at most the wide solver's score. Such a clock cannot distinguish the deadlines between these observed times. This is a post hoc bound on these features. With 16-bit cells and an explicit carry, W differed by less than 0.01% from the table-read build, while L actually increased. [Raw counts and exact feature bounds](results.json)

The preregistered clock comparison used each input's two-row executable as its reference. Each boot tested eight alternative labels on three inputs and three inclusive relative deadlines (1.25×, 1.5×, 2×). The historical narrow solver and its byte-identical matched build were timed under separate labels. These are 24 comparisons and 72 deadline cells per boot across eight distinct ELF files including the reference. A mixed native cutoff means that the 25 native pairings disagreed. Cutoffs are simulated from complete native executions.

| Feature used as the clock | Within ±20% of native median ratio, primary / repeat | Median absolute relative error, primary / repeat | Incorrect accepts, primary / repeat |
| --- | ---: | ---: | ---: |
| W | 0/24 · 0/24 | 39.27% · 38.07% | 54 · 54 |
| L | 2/24 · 3/24 | 37.37% · 35.82% | 48 · 48 |
| B | 3/24 · 3/24 | 54.82% · 54.19% | 54 · 54 |

There were two mixed native cells on primary and one on repeat. No feature produced a false timeout in this panel. Each missed the registered accuracy and verdict requirements. The first two inputs reuse the public study's 2,048 × 3,136 and 4,096 × 6,400 strings and answers. The independent third input has 3,008 × 4,992 characters drawn from a 16-letter alphabet. Each guest ran five native, two REP and two latency/operand-byte trials per case, on CPU 1 with one hardware thread per core. The second boot reversed the schedule. The VM and disk deletion receipts and SSH key removal records appear in the infrastructure evidence. [Protocol](protocol.json) · [Cloud measurements and cleanup](evidence/cloud.json)

## Reproduce

From this directory, replay the registered raw measurements with Python 3.11 or newer and the repository's NumPy study environment.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

For the payload-bound replay, supply the original registered Durante #148 archive, the Aonohako #195 edit overlay, and the Aonohako generator from the #195 merge at `docs/durante/gce-v13-edit-distance/prepare.py`. The packager checks all three digests. GCC 12.2 built the submitted binaries with the flags in the frozen plan. The packager checks every timed ELF against the independent bit-vector oracle. Its six new builds also exercise empty strings and the 65,535/65,536 representation boundary in both orientations. [Packager](prepare.py) · [Plan and compiler flags](frozen.json)

```sh
python3 -B prepare.py /path/to/crossed-study.tar.gz /path/to/edit-memory-overlay.tar.gz /path/to/edit-distance/prepare.py /tmp/edit-width.tar.gz
python3 -B replay.py --verify --payload /tmp/edit-width.tar.gz
```
