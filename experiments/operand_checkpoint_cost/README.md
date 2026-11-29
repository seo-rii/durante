# Operand-byte write checkpoint cost

The optimized client used **23.22% less target CPU** across 24 operand-byte measurements than the reference build on the same pinned Milan guest. The registered performance gate passed. All 40 matched instrumented pairs had identical instruction and REP counters. The 24 byte-mode pairs also had identical static latency and operand-byte totals. These agree at the root, process and image layers of all 80 terminal reports. All 104 runs matched the original problem outputs. [Frozen design](protocol.md) · [Guest records](evidence/guest.tar.gz) · [Complete paired results](results.json)

| Byte mode, four paired runs per cell | Reference CPU, median ms | Candidate CPU, median ms | Candidate / reference | Native CPU, median ms |
|---|---:|---:|---:|---:|
| dc-ordered / lazy_snapshot | 2803.57 | 1988.37 | 0.709 | 30.70 |
| dc-shuffled / lazy_snapshot | 2849.98 | 2043.46 | 0.717 | 33.47 |
| dc-braided / lazy_snapshot | 5040.30 | 3684.22 | 0.731 | 60.04 |
| dc-tree / lazy_snapshot | 3966.26 | 2937.62 | 0.741 | 54.18 |
| dc-tree / rebuild | 6235.14 | 5199.34 | 0.834 | 59.78 |
| dc-braided / component_scan | 7167.81 | 5691.49 | 0.794 | 85.67 |

Over those four paired repetitions on all six cells, aggregate CPU changed from 112.269 to 86.196 seconds, and aggregate elapsed time from 112.287 to 86.213 seconds. The median paired candidate/reference CPU ratio was 0.737, ranging from 0.706 to 0.836. Candidate measurement still cost 66.21× native CPU over these six cells. Ordinary and latency-only modes, exercised on the two order witnesses, had aggregate candidate/reference CPU ratios of 1.001 and 0.996. [Per-run timings and all outliers](results.json)

Of the 80 instrumented runs, 24 had an exact feature vector previously observed for the same binary, graph and mode in the independently booted connectivity study. Relative to the previous guest median, instruction counts ranged from 22 lower to 31 higher, byte-mode latency from 5.5 cycles lower to 7.75 higher and operand-byte counts from 32 lower to 32 higher. MOVS and STOS were identical. The two clients agreed exactly in every matched comparison on this guest. [Previous guest](../connectivity_latency/README.md) · [Cross-guest counts](results.json)

Both clients were release builds made with the same GCC 12.2 compiler, DynamoRIO 11.3 SDK and flags. The sealed v13 DynamoRIO runtime, static binaries, stdin and golden output hashes came from the previous study. Each child ran alone on CPU 1 of a private SMT-off AMD Milan guest with ASLR disabled. CPU and elapsed intervals included the whole instrumented launch and live publication. The reported ratios apply to these static programs and this guest. [Binary identities](registration.json) · [Guest configuration and cleanup](evidence/cloud.json)

## Reproduce

From this directory, run the cost replay and focused checks.

```sh
python3 -B -m unittest -v test_pairs
python3 -B replay_cost.py
```

To reproduce the registered input archive, use the original connectivity_latency payload and the exact reference and optimized shared libraries. The source revisions and binary digests are recorded in registration.json. Build both libraries with CMake Release, GCC 12.2 and the same 11.3 SDK. The source change and calibration data for each arm remain separate.

```sh
python3 -B prepare.py /path/to/connectivity-latency.tar.gz /path/to/reference/libdurante.so \
  /path/to/candidate/libdurante.so 15fe5e3a1db499294589bca35f269115767bd7e1 \
  /tmp/operand-cost.tar.gz /tmp/operand-cost-registration.json
cmp registration.json /tmp/operand-cost-registration.json
python3 -B replay_cost.py --payload /tmp/operand-cost.tar.gz
```
