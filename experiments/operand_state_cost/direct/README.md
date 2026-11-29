# Direct cumulative operand-byte cost on twelve contest programs

This guest compared the original client directly with the combined write-checkpoint and block-state changes. The six transfer combinations cover shortest path, edit distance and minimum coins. They were absent from both incremental cost studies. Each of the 48 matched pairs produced identical root, process and image counters, including nominal instructions, REP, latency and operand bytes. The live snapshot and golden output checks passed for all 96 instrumented launches and the 48 native controls completed with the same outputs. [Registered design](protocol.md) · [Complete individual pairs](results.json) · [CPU1 receipts](evidence/guest.tar.gz)

| Cohort, four paired repetitions per cell | Reference / candidate total CPU (s) | CPU reduction | Reference / candidate elapsed (s) | Candidate / native CPU | Cells with lower candidate median |
|---|---:|---:|---:|---:|---:|
| Six connectivity cells | 112.476 / 70.409 | 37.40% | 112.502 / 70.447 | 52.90× | 6/6 |
| Six transfer cells | 138.576 / 85.764 | 38.11% | 138.621 / 85.808 | 74.78× | 6/6 |
| All twelve cells | 251.052 / 156.174 | 37.79% | 251.124 / 156.255 | 63.03× | 12/12 |

| Input / solver | Native median (ms) | Original median (ms) | Final median (ms) | Median CPU ratio, final/original |
|---|---:|---:|---:|---:|
| dc-ordered / lazy_snapshot | 31.68 | 2821.41 | 1648.10 | 0.584 |
| dc-shuffled / lazy_snapshot | 34.13 | 2854.55 | 1670.85 | 0.585 |
| dc-braided / lazy_snapshot | 61.28 | 5062.13 | 3004.19 | 0.593 |
| dc-tree / lazy_snapshot | 54.27 | 3975.43 | 2382.69 | 0.599 |
| dc-tree / rebuild | 61.40 | 6235.17 | 4240.14 | 0.680 |
| dc-braided / component_scan | 90.08 | 7174.73 | 4662.68 | 0.650 |
| 20011 / radix | 6.78 | 377.67 | 212.56 | 0.563 |
| 20011 / block8 | 40.38 | 3698.02 | 2903.16 | 0.785 |
| 2879 / block-myers | 1.90 | 129.93 | 78.54 | 0.604 |
| 2879 / one-row | 16.52 | 884.39 | 412.98 | 0.467 |
| 3610093 / residue | 1.58 | 118.07 | 83.18 | 0.704 |
| 3610093 / bundles | 217.98 | 29442.15 | 17739.92 | 0.603 |

The 3610093 / bundles cell contributed 84.9% of aggregate reference CPU in the transfer cohort. Giving each of its six cells equal weight, the median final/original CPU ratio was 0.604.

The median of the 48 paired CPU ratios was 0.599, with a range of 0.436–0.791. Every paired execution used less CPU with the final client. These times include startup, process execution and live publication on one CPU of a private SMT-off AMD Milan guest. A fresh native run used the same input and binary in each repetition. The earlier stage decisions use their own two separate preregistered panels. [Incremental checkpoint result](../../operand_checkpoint_cost/README.md) · [Incremental block-state result](../README.md) · [VM and disk cleanup](evidence/cloud.json)

The first guest used the same registered schedule and binaries. Its lifecycle failed while recording the exit status on a full local filesystem, and no target archive was recovered before deletion. This report uses zero observations from that guest. On the replacement guest, two separately downloaded copies of the raw archive matched the remote SHA-256 before cleanup. VM and boot disk absence and credential deletion were checked for both. [First guest receipts](evidence/failed-guest.json) · [Replacement guest receipts](evidence/cloud.json)

## Replay

From this directory:

```sh
python3 -B -m unittest -v test_transfer
python3 -B replay_direct.py
```

The first input below is the frozen six-program write-checkpoint payload. The second is the original public fourteen-scope contest payload. Rebuilding the new archive verifies both input archive hashes, the original and final shared libraries, the submitted static binaries, the problem input bytes and the configured golden output digests.

```sh
python3 -B prepare_direct.py /path/to/operand-checkpoint-cost.tar.gz /path/to/connectivity-64ms.tar.gz \
  /path/to/final/libdurante.so /tmp/operand-direct.tar.gz /tmp/operand-direct-registration.json
cmp registration.json /tmp/operand-direct-registration.json
python3 -B replay_direct.py --payload /tmp/operand-direct.tar.gz --public-payload /path/to/connectivity-64ms.tar.gz
```
