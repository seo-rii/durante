# Terminal-verdict fixtures

These eight native submissions check terminal verdicts alongside the 240 successful-output timing cases. Four must return `Runtime Error`, and four must return `Memory Limit Exceeded`. The verdict cases have their own denominator and do not enter the CPU accuracy calculation.

| Expected verdict | Cases | Limits |
| --- | --- | --- |
| Runtime Error | C++ nonzero exit and abort, Rust panic and nonzero exit | 128 MiB |
| Memory Limit Exceeded | C++ heap and anonymous mapping, Rust contiguous vector and retained chunks | 64 MiB |

Each memory fixture touches one byte per page of 96 MiB and holds it for 250 ms. Each request has a five-second CPU cap, a 15-second wall cap and a 16 KiB output cap. Source, executable and uncompressed request hashes bind the expected verdict to the built fixture.

Build the packet with C++20 and Rust 2024 compilers. Use a new destination directory.

    python3 -B prepare.py /path/to/verdict-wires
    python3 -B execute.py /path/to/verdict-wires http://127.0.0.1:8080 > observations.json

Pass `--control-packet /path/to/expanded-wires` to check that the same worker also returns `Accepted` for the registered C++ coin and Rust grid controls. The Aonohako expanded study's `verdicts.py` reads the negative observations alongside their manifest. A missing result, transport failure, request mismatch or different verdict fails that case. Its combined scorer also applies the inclusive ±30% or ±10 ms timing gate to the 240 timing cases.
