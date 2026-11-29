# Repeated store destinations in minimum-coin dynamic programming

A single new counter corrected the three false accepts at 2× on each of two fresh AMD Milan guests. It counts consecutive executions of the same scalar store instruction that write to the same address. The original amount-first solver showed 8.98–10.49 million such repeats on the three large inputs. A solver that holds the current minimum in a register showed 1,203–1,357 repeats, the same as the coin-first reference.

The candidate still timed out correct register-accumulator solutions. It put three of seven held-out time ratios within ±20% on each boot. The prior basic score put zero within ±20%. Collecting the counter increased median collector CPU to 3.73× and 3.74× the ordinary meter. Both the registered accuracy and collection-cost criteria failed. [Registration](https://github.com/seo-rii/durante/commit/ecebbedf93cdb02a44c099fd181d4ee770dd0dd0) · [Exact results](results.json)

| Held-out solver / denominations | Native ratio, primary / repeat | Basic ratio | Ratio with reuse |
| --- | ---: | ---: | ---: |
| Amount-first, powers of 3 | 2.843 / 2.863 | 1.741 | 2.384 |
| Amount-first, powers of 2 | 2.609 / 2.591 | 1.741 | 2.384 |
| Amount-first, powers of 17 | 3.057 / 2.989 | 1.834 | 2.454 |
| Accumulator, powers of 3 | 1.014 / 0.974 | 1.586 | 1.586 |
| Accumulator, powers of 2 | 0.971 / 0.940 | 1.586 | 1.586 |
| Accumulator, powers of 17 | 1.109 / 1.096 | 1.687 | 1.687 |

Each row uses the coin-first solver on the same 2,097,169 target and denomination set as its reference. A seventh held-out comparison used the accumulator on the 524,309 training input. Its relative time remained overestimated by 58.9% and 58.5%. Across all seven comparisons, the median absolute error went from 52.17% to 52.17% on primary and 53.93% to 53.92% on repeat. At 1×, 1.5×, 2× and 3× there were 25 determinate native cells and three mixed cells per boot. Correct predictions increased from 17 to 20 on both guests. The five remaining errors on each were false timeouts. [Per-case estimates and all deadlines](results.json)

## What the counter observes

The DynamoRIO client assigns each supported original store PC a record when it translates basic blocks. The eligible instruction is a MOV from a general-purpose register to 1, 2, 4 or 8 bytes of memory with ordinary 64-bit base/index/displacement addressing. At execution it compares the effective destination with the last address seen at that same PC. An identical address adds one repeat. The first visit only records the address. Interleaved visits to other instructions preserve that site's history. The client requires a trusted uninterrupted single-process, single-thread, single-image diagnostic execution with traces disabled. The original work client independently checks completion, signal count and process identity.

In the original amount-first binary the inner loop reloads the current minimum, compares the predecessor and stores the result at address held in `rdi`. On the large power-of-three input the store at `0x403deb` accounts for **10,485,487 of 10,486,712** repeats. Coin-first advances the destination every iteration. The accumulator similarly writes one completed minimum per amount. A repeated address can also come from unrelated stores in library code. The measurement records attempted stores and provides a proxy for the loop's reload pattern. Elapsed store-forwarding latency, intervening writes and the identity of a consuming load fall outside this count. [Client](probe.c) · [Original C++ solvers](../coin_scale/coin.cpp) · [Accumulator source registration](https://github.com/seo-rii/durante/commit/2b7e62dc2e42bc12b22b8331a2c45c38de3581b8)

## Fit and collection

The baseline work is `W = instructions + REP bytes`, proportional to the public v13 basic time before integer rounding. For a repeat count `R`, both the alternative and reference score use `W + pR`. The registered fit uses only the median of five native CPU readings per original solver from the primary guest on target 524,309 with powers of three. Their median time ratio sets the one coefficient to exactly **40361374906/5404048881** work units per repeat. All relative predictions on both guests use this same coefficient. A native deadline is determinate when every combination of five alternative and five reference native readings yields the same verdict. Equality at the limit counts as accepted. [Protocol](protocol.json)

Each guest ran 12 input/executable pairs five times natively, twice under the ordinary meter and twice with both clients in one process. The second boot reversed the schedule. Each child ran on CPU 1 with one hardware thread per core. Neither guest recorded steal ticks on the measured CPU. Exact instruction and REP counts matched across the ordinary and joint runs and the additional telemetry repeated. Joint collection ranged from 1.86× to 5.73× ordinary meter CPU over the 24 guest/case combinations. Times include process startup, input and output. The two VMs and boot disks returned HTTP 404 after teardown and both per-instance SSH keys were removed. [Hashes and cleanup](evidence/cloud.json)

## Replay

Run these commands in this directory with Python 3.11 and the existing NumPy study environment.

```sh
python3 -B -m unittest
python3 -B replay.py --verify results.json
```

To build and run the assembly control with the prepared DynamoRIO 11.3 SDK and launcher, use the following commands. The fixture exercises two interleaved scalar store sites, repeated and changing indexed destinations, and an immediate store outside the supported instruction class.

```sh
cmake -S . -B /tmp/reuse-build -DCMAKE_BUILD_TYPE=Release \
  -DDynamoRIO_DIR="$SDK/cmake" -DDURANTE_TEST_DRRUN="$DRRUN"
cmake --build /tmp/reuse-build
ctest --test-dir /tmp/reuse-build --output-on-failure
```

The guest packager requires the unpacked original coin study, the built client and the exact accumulator ELF. It verifies the original runtime and executable digests and emits a fresh deterministic archive, registration and plan. [Arguments](prepare.py) · [Registered files](registration.json) · [Original workload](../coin_scale/)
