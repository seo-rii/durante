# Follow-up timing suites

The runtime matrix has 90 cases across C++20, Rust 2024, Java 21, Erlang, PyPy and JavaScript. Each language contributes three solver sources omitted from the 240-case registration, with five size bands per source. This checks transfer to other submissions and includes small inputs where startup can dominate.

The native sensitivity suite has 48 cases. C++ Coins crosses six target sizes with four denomination counts. Rust Grid crosses six grid sizes with four layouts. The layouts cover nearly open grids, connected obstacles, partitioned grids with an unreachable goal and narrow corridors. At each grid size, the layouts change how many cells the solver can visit.

The manifests record SHA-256 digests of each input, exact oracle output and solver source. Inputs are disjoint from earlier registered panels and from each other. The matrix exercises different solver sources, while the sensitivity suite keeps the affected solvers fixed so input changes can be studied directly.

```sh
python3 -B experiments/contest_confirmation/followup_suites.py runtime-matrix --verify
python3 -B experiments/contest_confirmation/followup_suites.py native-sensitivity --verify
python3 -B -m unittest discover -s experiments/contest_confirmation -p 'test_*.py'
```

Add `--export <new-directory>` to materialize a suite's inputs, oracle outputs and manifest. The runtime matrix needs all six toolchains on PATH. Local oracle verification compiles the referenced solvers and checks their actual exit status and stdout.

For timing qualification, run each input against a pinned reference and the exact model selected before measuring. Report each suite individually and retain missing measurements in its denominator. The inclusive per-case band is 10 ms absolute or 30% relative error.
