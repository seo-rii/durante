# Long native submissions for a common judging clock

Twelve distinct standard-input submissions exercise six existing C++ and Rust solvers. Each solver receives two different generated inputs. Problem sizes were chosen using ordinary local CPU time before collecting either endpoint’s timings. The size tiers describe the inputs. The ordinary CPU duration of a case depends on the reference machine.

| Language | Problem | Algorithm executed by the submission | Independent expected output |
| --- | --- | --- | --- |
| C++20 | IOI 2014 Wall | Compose range clamps in a lazy segment tree | For each height threshold, resolve the final applicable update in reverse order |
| C++20 | Minimum coin change | Dynamic programming over amount and denominations | An explicit coin decomposition attains the largest-denomination lower bound |
| C++20 | Single-source shortest paths | Bellman–Ford with early termination | The positive forward chain gives the exact distances, and positive backward edges cannot improve them |
| Rust 2024 | Longest common subsequence | Two-row dynamic programming | Bit-parallel prefix-length differences |
| Rust 2024 | Polynomial multiplication | Schoolbook integer convolution | Packed arbitrary-precision integer multiplication with sufficient space for every coefficient |
| Rust 2024 | Grid reachability and shortest path | Breadth-first search | Connected open grid lines and the open perimeter determine reachability and endpoint distance |

The inputs contain a single ordinary problem instance each. All twelve stdin hashes are distinct. The largest grid is under 25 MiB and every expected stdout is under 2 MiB. Wall stays within the original solver’s limits of two million positions and 500,000 updates. Its two output streams contain one decimal height per position.

Run from this directory with Python 3.10 or later. The destination must be new.

    python3 -B -m unittest -q
    python3 -B corpus.py | cmp - manifest.json
    python3 -B corpus.py --export /tmp/durante-long-native

The export contains a registered manifest and one `.in` and `.out` file for each case. The manifest also identifies the exact source path and SHA-256 of each submission. The tests compare every generator’s expected result with a separate small-instance algorithm.
