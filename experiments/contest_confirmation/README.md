# One hundred confirmation inputs for one general contest clock

This holdout registers 100 distinct inputs, sources and exact stdout oracles for six runtime profiles. Input dimensions, shapes and seeds are fixed in the generators. The registration contains no elapsed times or clock coefficients. It supplies a future independent test of a previously frozen common clock. Correct local stdout validates the fixtures. A timing claim requires a separate measured trial.

| Runtime | Cases | Solvers |
|---|---:|---|
| C++ | 20 | Minimum coins, Bellman–Ford, Catch the Plane, Dreaming, Posterize |
| Rust | 20 | LCS, polynomial convolution, grid BFS, Rice Hub, Money for Nothing |
| Java | 15 | Grid BFS, Fenwick tree, KMP |
| Erlang | 15 | Heap Dijkstra, sorting and binary search, iterative DFS |
| PyPy | 15 | LCS, Dijkstra, interval cover |
| Node.js | 15 | Iterative DFS, grid BFS, Fenwick tree |

Each native source contributes four inputs. The five IOI and ICPC World Finals solvers reuse independent reference implementations from the contest archive. The other five native solvers use geometry- or algorithm-specific checks, including carry-free integer multiplication for polynomial coefficients and a bit-parallel oracle for LCS. Each managed source contributes five inputs with its own seed domain. Minimum interval cover uses a greedy solver and an endpoint shortest-path oracle, including an input with a gap. The Node.js tree traversal uses an explicit stack so the deepest paths run with the normal runtime options. Its five inputs and oracle outputs keep the original registered bytes. All twelve managed source files differ from the preceding 100-case mixed study. [Native sizes and seed](native.py) · [Managed sizes and seed](managed.py) · [Registered inputs](manifest.json)

From this directory, reproduce the manifest without writing out problem inputs. The second command also builds the 22 source files and checks every run's output bytes. It needs the local C++, Rust, Java and Erlang toolchains, PyPy and Node.js. These commands collect no target-run timings.

    python3 -B register.py | cmp - manifest.json
    python3 -B register.py --verify | cmp - manifest.json
    python3 -B -m unittest discover -s . -p 'test_*.py'

Use the following command when the individual input and expected output files are needed. The destination must be a new directory. Files use the case identifier with an `.in` or `.out` suffix.

    python3 -B register.py --export /tmp/durante-contest-confirmation

The independent comparison checks the 100 stdin SHA-256 digests against the 512 distinct earlier inputs from four 100-input cohorts, the twelve long native submissions, and the 100-case mixed panel. The native and managed SHA-256 records preserve distinct program/input pairs wherever an algorithm appears in two languages. [Previous six study manifests](https://github.com/seo-rii/aonohako/tree/d990c61243929696b086048f74657d4360eca97d/docs/durante)
