# Writing the minimum once per amount in coin change

On two CPU-pinned AMD Milan guests, accumulating the minimum in a register made the amount-first solver **2.35–2.99× faster** on six inputs. The corresponding instruction-plus-REP clock moved by only **1.093–1.098×**. Keeping the same iteration order while changing the generated loop closed **93.8–101.1%** of the native median time gap to the coin-first reference. The directional predictions in the registration held on both guests. [Preregistered comparison](https://github.com/seo-rii/durante/commit/2b7e62dc2e42bc12b22b8331a2c45c38de3581b8) · [Exact results](results.json)

| Target | Coin base | Primary native ms, coin-first / amount-first / accumulator | Repeat native ms, same order | v13 work speedup, amount-first / accumulator |
| ---: | ---: | ---: | ---: | ---: |
| 524,309 | 3 | 4.138 / 9.795 / 4.104 | 4.084 / 9.738 / 4.036 | 1.098× |
| 524,309 | 5 | 3.885 / 9.966 / 4.131 | 3.957 / 9.923 / 4.050 | 1.098× |
| 524,309 | 11 | 3.714 / 9.591 / 4.076 | 3.790 / 9.541 / 4.018 | 1.093× |
| 2,097,169 | 3 | 12.267 / 35.053 / 12.189 | 12.304 / 35.119 / 12.064 | 1.098× |
| 2,097,169 | 5 | 11.466 / 35.862 / 12.276 | 11.579 / 35.838 / 11.995 | 1.098× |
| 2,097,169 | 11 | 11.034 / 35.411 / 12.124 | 11.159 / 35.304 / 11.956 | 1.097× |

Each input contains six consecutive powers of its base starting at one. For target 2,097,169 and base three the amount-first inner loop writes the destination 12,582,656 times. The accumulator writes it 2,097,169 times, once after each denomination loop. Both visit the same predecessor amounts in the same order. All three programs initialize the entire DP table and compute the same minimum. The coin-first and amount-first executables are byte-identical to the two originals in the earlier study. [Original solvers](../coin_scale/coin.cpp) · [Accumulator](accumulator.cpp)

## What changed in the executable

GCC 12.2 retained a load and store to the current amount on each eligible denomination in the original executable. The accumulator binary keeps the minimum in a register across the inner loop. The coin-first reference also performs load/min/store operations, advancing its destination by four bytes each iteration.

| Solver | Selected instructions from the registered, stripped x86-64 ELF |
| --- | --- |
| Amount-first | `403ddd: mov ecx,[rdi]`, `403de8: cmovg edx,ecx`, `403deb: mov [rdi],edx`, inner backedge at `403df4` |
| Accumulator | `403ddf: mov edx,[rdi+rdx*4]`, `403de7: cmovg ecx,edx`, inner backedge at `403df1`, destination store at `403df3` |
| Coin-first | `403df3: mov ecx,[rax]`, `403dfd: add rax,4`, `403e01: mov [rax-4],edx`, inner backedge at `403e07` |

This is consistent with a cost for repeatedly updating the same memory destination while keeping a running minimum. Register allocation, addressing and instruction scheduling also changed. The study collected no hardware stall events, so it cannot assign a cycle count to store forwarding or isolate its contribution.

## Relative deadline decisions

Across the six inputs, each boot compared the two alternatives to coin-first at 1×, 1.5×, 2×, 2.5× and 3×. Each native decision uses all 49 pairings of seven full runs per solver on the same boot. Cells with native outcomes on both sides remain mixed. The ratios of the sealed v13 scores were computed from the recorded work. These are replayed relative deadlines.

| Alternative, per boot | Correct AC | Correct TLE | False AC | False TLE | Native mixed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original amount-first | 5 | 12 | 11 | 0 | 2 |
| Accumulator | 18 | 3 | 0 | 6 | 3 |

The same compiler change thus flips the direction of the clock error. At the 1.5× deadline on every input, all native accumulator/reference pairs accepted while the work ratio of 1.585–1.629 timed out. The results apply to these static C++ executables, denomination systems and CPU platform. [Per-input judgments](results.json)

## Reproduce

Run these commands from this directory with the existing capacity-miss Python environment and a C++ compiler.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

For a full binary replay, give the packager the registered archive from the original coin study. Use GCC 12.2.0 and the same static toolchain. The packager checks that source archive and produces a new workload archive, plan and registration. The optional payload check disassembles the submitted ELFs and verifies the loop instructions and backedges above.

```sh
python3 -B prepare.py /path/to/coin-scale-registered.tar.gz /tmp/new-coin-store.tar.gz
python3 -B replay.py --verify --payload /tmp/new-coin-store.tar.gz
```

Each guest measured 18 executable/input pairs in seven native and two Durante rounds, giving 324 executions in total. Guest CPU 1 had one thread per core. The second guest reversed the registered schedule. The replay checks output and executable identity, child user plus system CPU time, process records, every kernel exec trace, counter repeatability and guest teardown. [Platform and deletion receipts](evidence/cloud.json) · [Primary raw archive](evidence/primary.tar.gz) · [Repeat raw archive](evidence/repeat.tar.gz)
