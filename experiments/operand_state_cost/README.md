# Block-entry thread state lookup cost

Reusing the known per-thread state at the operand-byte callback yielded **18.39% lower aggregate CPU** over 24 byte-mode launches on the same guest as the optimized write-checkpoint reference. This is a **pass** against the registered 10% improvement. Candidate median CPU was lower on 6 of six inputs, with 0 above the 5% per-cell regression allowance. All 80 instrumented reports and live snapshots had exact reference/candidate counter agreement in matched pairs. All 104 completed outputs matched the original problem answers. [Frozen protocol](protocol.md) · [All paired costs](results.json) · [CPU1 target records](evidence/guest.tar.gz)

| Solver/input | Reference CPU, median ms | Candidate CPU, median ms | Candidate / reference | Native CPU, median ms |
|---|---:|---:|---:|---:|
| dc-ordered / lazy_snapshot | 1990.35 | 1628.55 | 0.818 | 30.98 |
| dc-shuffled / lazy_snapshot | 2032.53 | 1664.95 | 0.819 | 32.92 |
| dc-braided / lazy_snapshot | 3686.13 | 3003.01 | 0.815 | 59.19 |
| dc-tree / lazy_snapshot | 2925.36 | 2380.65 | 0.814 | 51.49 |
| dc-tree / rebuild | 5185.20 | 4228.00 | 0.815 | 59.76 |
| dc-braided / component_scan | 5674.10 | 4628.10 | 0.816 | 88.34 |

Aggregate target CPU was 86.022 s for the reference and 70.201 s for the candidate. Aggregate elapsed time changed from 86.013 to 70.200 s. The individual candidate/reference paired CPU ratios ranged from 0.811 to 0.825, and their median was 0.815. The candidate cost 54.46 times same-guest native CPU in aggregate. The ordinary and latency-only control ratios were 1.004 and 1.005. [Per-execution CPU and elapsed times](results.json)

The reference here is the exact candidate library from the previous six-case write-checkpoint study. Its 40 of 40 matched repetitions across the two boots produced identical feature vectors. Cross-guest drift does not enter the paired cost gate. The runtime, shuffled arm order, workload and output hashes were frozen before the new guest was created. The measurement covers complete static C++ launches on one SMT-off AMD Milan CPU with live publication enabled. [Reference experiment](../operand_checkpoint_cost/README.md) · [Registered client hashes](registration.json) · [Instance, disk and credential cleanup](evidence/cloud.json)

The direct original-to-final study also tested six previously unmeasured shortest-path, edit-distance and minimum-coins combinations on the same guest as the six known cells. [Direct cost confirmation, per-cell results and raw captures](direct/README.md)

## Replay

From this directory:

```sh
python3 -B replay_state.py
```

To rebuild the registered payload, use the connectivity_latency archive and the release shared libraries for the two source revisions recorded in registration.json. Both builds used GCC 12.2 and the same DynamoRIO 11.3 SDK. The previous study describes the runtime and input archive.

```sh
python3 -B prepare_state.py /path/to/connectivity-latency.tar.gz /path/to/reference/libdurante.so \
  /path/to/candidate/libdurante.so 9bde26cce1b6ed253fa3a5fa45db05a5c8c246d0 \
  /tmp/operand-state.tar.gz /tmp/operand-state-registration.json
cmp registration.json /tmp/operand-state-registration.json
python3 -B replay_state.py --payload /tmp/operand-state.tar.gz
```
