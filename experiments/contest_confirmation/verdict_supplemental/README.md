# Supplemental terminal verdict fixtures

This suite registers one Runtime Error case and one Memory Limit Exceeded case in each of six runtimes. The input selects the failure path within a runtime. These cases have a separate registration and denominator from the timing corpus and the original eight verdict fixtures.

| Runtime | Runtime Error | Memory Limit Exceeded |
| --- | --- | --- |
| C++20 | Raises SIGFPE | Touches pages of a page-aligned allocation |
| Rust 2024 | Aborts | Retains a filled boxed slice |
| Java 21 | Throws an uncaught exception | Touches off-heap pages through the JDK's Unsafe allocator |
| Erlang | Halts with exit status 29 | Retains a large off-heap binary |
| PyPy | Raises an uncaught exception | Touches pages in a retained bytearray |
| Node.js | Throws an uncaught exception | Retains a filled Buffer |

The native memory cases request a 64 MiB cap and retain at most 96 MiB of program data. The managed memory cases request a 128 MiB cap and retain at most 192 MiB of program data. The retained memory is bounded even in a worker with a misconfigured cap. A memory case must return the exact terminal Memory Limit Exceeded verdict.

Generate the source registration without compiling, or reproduce the gzip execute request packet with C++20, Rust 2024, OpenJDK 21 and Erlang compilers on PATH.

```sh
python3 -B prepare.py | cmp - registration.json
python3 -B prepare.py /dev/shm/new-verdict-supplemental-packet
python3 -B -m unittest discover -s . -p 'test_*.py'
```

Send the packet to a local ordinary or standard-v1 worker that has all six runtimes installed. Record a separate observation file for each worker profile.

```sh
python3 -B ../verdict_fixtures/execute.py /dev/shm/new-verdict-supplemental-packet http://127.0.0.1:PORT > observations.json
python3 -B verify.py /dev/shm/new-verdict-supplemental-packet observations.json
```

Compilation and manifest checks establish packet integrity. The worker comparison checks the actual terminal verdicts, with missing and transport-ineligible cases counted as failures.
