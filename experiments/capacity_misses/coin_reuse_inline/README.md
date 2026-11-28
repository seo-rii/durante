# Inline collection of repeated scalar store destinations

Collecting the same store telemetry inline saved **64.1% and 64.3% of joint collector CPU** at the median of 12 workloads on two pinned AMD Milan guests. All 24 workload/guest comparisons were faster. Every observed instruction count, REP counter, store count, most frequently repeating store PC and frozen relative clock estimate matched the clean-call client. Median cost relative to the ordinary Durante meter was **1.276× and 1.273×**, slightly above the registered 1.25× cost ceiling. [Prospective protocol](https://github.com/seo-rii/durante/commit/4c84a26f072008b85822e4956942c2521dc75629) · [Exact results](results.json)

| Guest | Workloads faster / tested | Median inline / clean-call CPU | Per-case inline / clean-call range | Median inline / ordinary CPU | Per-case inline / ordinary range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Primary | 12/12 | 0.359 | 0.239–0.695 | 1.276 | 1.189–1.386 |
| Repeat | 12/12 | 0.357 | 0.237–0.700 | 1.273 | 1.190–1.391 |

For example, on the primary guest the medium coin-first solver's ordinary, clean-call joint and inline joint CPU medians were 37.9, 126.8 and 52.6 ms. On the long power-of-three amount-first solver they were 92.6, 404.3 and 113.4 ms. Each includes the entire process. The study covered three minimum-coin executables and four target/denomination combinations. Measurements on other algorithms and CPU platforms require separate evidence. The relative-time errors of the fixed model, including its overestimate for the register-accumulator solver, carry over with the identical counters. [Original accuracy study](../coin_reuse/README.md)

## Implementation and controls

The diagnostic recognizes the original client's scalar GPR MOV stores, associates each original store PC with a table entry at translation, and updates that entry before the application store. It allocates the table in DynamoRIO's code-cache-reachable heap and emits RIP-relative memory operands for its fields. A zero-displacement base-only address can often use its application register directly. Other forms compute the original effective address with LEA before saving flags. Private raw TLS saves the application scratch registers. The emitted sequence saves and restores all six arithmetic flags before the application store. An initial zero address gets its first visit without a repeat. A wrapped visit count marks the run invalid at exit. These diagnostics are for completed uninterrupted single-thread, single-image workloads. [Inline client](inline.c)

The differential assembly fixture checks all six arithmetic flags, overlapping address/scratch registers, interleaved indexed sites, multiple store widths, output data, visit counts and the most frequently repeating PC. A separate fixture runs the same emitter against synthetic addresses supplied in an application register, while actual stores write to mapped memory. Its stream begins with two zero addresses, contains two maximum addresses and returns to zero. It also seeds a counter at its maximum and requires rejection of that run. [Differential fixture](fixture.S) · [Emitter edge checks](edge/check.py)

## Collection and replay

Each boot executed 12 cases with five native controls and three repetitions each under the ordinary meter, the clean-call joint configuration and the inline joint configuration. The guest installed the active secondary client at the same pathname before each joint run and checked its digest. Each worker ran on CPU 1 with one thread per core, and the repeat reversed the entire schedule. Both new boots recorded zero CPU-1 steal ticks. Replay checks all 336 new process records and the original study's 216 executions, including CPU traces, numeric oracles, sealed engine identity and the two per-boot sets of previously frozen store telemetry. Both VMs and boot disks were deleted and the temporary keys removed. [Guest receipts](evidence/cloud.json)

Run from this directory with Python 3.11 or newer, the study's NumPy environment and the prepared DynamoRIO 11.3 SDK. Set `DRRUN` to the prepared launcher and `CLEAN` to the original store-reuse client.

```sh
cmake -S . -B /tmp/inline-build -DCMAKE_BUILD_TYPE=Release \
  -DDynamoRIO_DIR="$SDK/cmake" -DDURANTE_TEST_DRRUN="$DRRUN" -DDURANTE_TEST_REFERENCE="$CLEAN"
cmake --build /tmp/inline-build
ctest --test-dir /tmp/inline-build --output-on-failure
cmake -S edge -B /tmp/inline-edge -DCMAKE_BUILD_TYPE=Release \
  -DDynamoRIO_DIR="$SDK/cmake" -DDURANTE_TEST_DRRUN="$DRRUN"
cmake --build /tmp/inline-edge
ctest --test-dir /tmp/inline-edge --output-on-failure
python3 -B -m unittest
python3 -B replay.py --verify results.json
```

The packager accepts the original registered guest archive, the inline client and three fresh output paths. It verifies the input archive, copies the exact executable/client bytes and emits the new archive, registration and plan. [Packager](prepare.py) · [Registered hashes](registration.json)
