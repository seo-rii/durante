# Linear write-suffix accounting during block translation

The client attaches the number of logical instructions remaining in a block to each application store. Computing that number by walking the current instruction list for every store revisited both the application code and the instrumentation already inserted. The client now carries an inclusive remaining count through its existing insertion pass. The analysis and insertion passes share the instruction and emulation-label rules. A physical write inside an emulation region still has a zero suffix. The change affects translation, with the same measurement code emitted for the target.

## Whole CLI cost

Two independent AMD Milan guests ran the complete Rust CLI and the same patched DynamoRIO runtime, pinned to CPU 1 with one thread per core. Each paired observation used the same executable, input, fixed client pathname, processor profile, and software-work budget. The two client builds were installed at that pathname in alternating order before launching each process. Each program ran in a fresh process and translated its own blocks. CPU includes the CLI, launcher and instrumented target. Both arms reused the guest's ordinary filesystem page cache. [Protocol registered before either VM existed](https://github.com/seo-rii/durante/commit/e42a4a35b1154737df01da76ebb36543cf2dc264)

The table shows the median of eight paired candidate/baseline CPU ratios on each boot. The tiny inputs emphasize startup and translation. The full inputs exercise the existing edit-distance and coin-change benchmark workloads.

| Solver | Tiny primary | Tiny repeat | Full primary | Full repeat |
| --- | ---: | ---: | ---: | ---: |
| Edit distance, two rows | 0.970 | 0.972 | 0.980 | 0.979 |
| Edit distance, 16-bit full table | 0.979 | 0.973 | 0.981 | 0.984 |
| Coin change, amount first | 0.971 | 0.973 | 0.979 | 0.984 |
| Coin change, coin first | 0.969 | 0.978 | 0.986 | 0.983 |

The candidate took less CPU in 62/64 completed-run pairs on the first boot and 63/64 on the second. Tiny-input median paired CPU decreased 2.1–3.1%, and full-input CPU decreased 1.4–2.1%. Both boots missed the preregistered target of a 5% reduction for at least three tiny inputs. Each full workload passed the 5% regression check. These eight inputs estimate the magnitude of a small startup and translation saving for these particular binaries. [Per-cell times and counts](results.json)

All 256 ample-budget runs returned their registered stdout. Instructions, MOVS and STOS totals matched exactly across arms, repetitions and guests for each executable/input. Another 128 full-input invocations crossed a real two-million-unit live work budget; the CLI stopped their target and reported a live observation every time. Polling can stop different repetitions after different amounts of executed work, so tight-budget CPU ratios are reported separately. [Primary receipts](evidence/primary.tar.gz) · [Repeat receipts](evidence/repeat.tar.gz)

## Replay

From this directory, run the following commands using Python 3.11 or newer. The optional payload check verifies every registered byte used by the guests.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
python3 -B replay.py --verify --payload /path/to/registered.tar.gz
```

To rebuild the payload, build the client at base revision `bc14a294` and at candidate `e42a4a35` with CMake Release, GCC 12.2 and DynamoRIO SDK 11.3.0-1. Build the Rust CLI with `cargo build --locked --release` using rustc 1.94.0 for x86_64-unknown-linux-gnu. Use the registered edit-width and coin-reuse archives as the first two inputs. The packager checks their SHA-256 hashes and copies the original executable and input bytes. Use fresh paths for the staging directory and archive. [Compiler-controlled edit inputs](../capacity_misses/edit_width/) · [Coin inputs](../capacity_misses/coin_reuse/)

```sh
python3 -B prepare.py edit-width.tar.gz coin-reuse.tar.gz \
  baseline/libdurante.so candidate/libdurante.so target/release/durante \
  stage registered.tar.gz registration-rebuilt.json
```
