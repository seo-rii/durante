# Native glibc dispatch and the x86-64-v2 timing profile

On a local AMD EPYC 7B12, CPU feature selection changed the glibc routines chosen by two registered static C++ programs. A native process with a glibc CPU-feature mask selected the same targets as Durante's x86-64-v2 profile at **all 33 indirect-function relocation slots** in each executable. Across eight alternative/reference timing comparisons, the largest observed change between the two native modes was **2.03%**. In particular, random-text Z/KMP moved from 1.4270× to 1.4191×. The earlier fixed-profile clock predicted 2.411×. Dispatch selection alone is insufficient to explain that gap on this host. [String timing study](../string_matching/) · [Weighted paths](../path_mwis/)

## Which implementations executed

The selector check used the registered random-text Z and long full-table path executables. After glibc initialized and the program reached its first input read, the collector read each resolved address from the child's static ELF relocation table. It then supplied the registered input and checked the exit and answer. Host native and Durante with the host profile agreed on every address. Masked native and Durante x86-64-v2 also agreed on every address. Changing between profiles changed 30 of the 33 slots for each program.

| Function | Host native and Durante host | Masked native and Durante x86-64-v2 |
| --- | --- | --- |
| memcpy, memmove | AVX unaligned | SSSE3 |
| memset | AVX2 unaligned | SSE2 unaligned |
| memcmp | AVX2 MOVBE | SSE2 |

The symbolized builds have the same code, read-only data, relocation entries and GOT/PLT contents as the submitted ELFs. Rebuilding with the registered compiler flags reproduced each stripped executable byte for byte. The feature mask applies to glibc dispatch in this setup. Application code that directly checks CPUID may observe different bits. The 33-slot comparison covers the two named binaries. The complete slot addresses, resolver and target symbols for all four arms are archived.

## Effect on native solver/reference ratios

Each native run processed its registered input and printed the oracle answer. There were six original solver/input pairs per problem family and two native arms per pair. Each arm ran 32 times per pair, giving 768 executions. In each of 16 rounds, the collector shuffled the cases and alternated the four-run order between host/masked/masked/host and masked/host/host/masked. Both arms had the same environment byte length. Each ratio divides the solver’s median child user plus system CPU by the corresponding reference’s median under the same arm.

| Solver and input | Host native | Masked native | Relative change |
| --- | ---: | ---: | ---: |
| Naive, random text | 0.7861 | 0.7982 | +1.54% |
| Z, random text | 1.4270 | 1.4191 | −0.55% |
| Naive, periodic text | 5.6157 | 5.5016 | −2.03% |
| Z, periodic text | 1.8720 | 1.8575 | −0.77% |
| Delta, short path | 1.0327 | 1.0494 | +1.62% |
| Full table, short path | 1.6014 | 1.5893 | −0.76% |
| Delta, long path | 1.0262 | 1.0270 | +0.08% |
| Full table, long path | 1.7445 | 1.7455 | +0.06% |

The original ML4 plus gshare ratio was identical across both upstream boots in every case. Holding it fixed and changing the local native reference gives the following absolute relative errors. The large periodic-naive error persists in both modes.

| Input and solver | Research score ratio | Error against host native | Error against matched native |
| --- | ---: | ---: | ---: |
| random, naive | 1.086 | 38.16% | 36.06% |
| random, z | 2.411 | 68.99% | 69.92% |
| periodic, naive | 15.787 | 181.13% | 186.96% |
| periodic, z | 2.922 | 56.10% | 57.31% |
| short, delta | 1.018 | 1.42% | 2.99% |
| short, table | 1.846 | 15.28% | 16.16% |
| long, delta | 1.014 | 1.18% | 1.26% |
| long, table | 1.535 | 12.01% | 12.06% |

The timing runs used logical CPU 2 and had zero major faults and zero recorded CPU steal ticks. Its SMT sibling CPU 6 was busy. The local native ratios and their differences describe this one host and workload schedule. The original Milan measurements were taken on other guests, with one hardware thread per core. This experiment leaves those data and solver scores intact.

## Replay and fresh collection

From this directory, run:

```sh
python3 -B -m unittest
python3 -B replay.py --verify results.json
```

The replay verifies the original registration identities, matches the complete schedule to the 768 integer CPU records, and recalculates the selector comparisons and timing ratios. The collector checked every program’s output before retaining its timing. The archived timing rows contain CPU time and resource usage. [Protocol](protocol.json) · [Raw observations](evidence.tar.gz) · [Exact rational results](results.json)

On a Linux x86-64 host with the original GCC 12.2.0 toolchain and registered glibc static archives, a new sample can be collected using the original matcher and weighted-path payloads. Supply an available CPU and a new output directory. Selector observation uses read-only access to the collector’s own waiting child at the IFUNC slots listed by the program’s ELF.

```sh
python3 -B collect.py --matcher-payload PATH_TO_REGISTERED_MATCHERS \
  --path-payload PATH_TO_REGISTERED_PATHS --cpu 2 --output observations
python3 -B replay.py --observations observations
```
