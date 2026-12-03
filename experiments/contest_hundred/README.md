# One hundred contest inputs for a common judging clock

This registration contains **100 distinct standard inputs and 20 distinct problems**. Each problem has five freshly generated inputs with different sizes. All five use the same submission. The corpus is shared by the pinned native CPU reference and the Cloud Run clock experiment. The per-case manifest binds the input, expected output and submission source to SHA-256 digests. Timing results and clock qualification belong to the consuming experiment.

| Family | Problems | Registered executions |
|---|---|---:|
| C++ | IOI Wall, ICPC Catch the Plane, IOI Dreaming, IOI Scrivener, ICPC Posterize | 25 |
| Rust | IOI Rice Hub, ICPC Money for Nothing, polynomial convolution | 15 |
| Java | Dijkstra, deep tree traversal, interval scheduling | 15 |
| Erlang | Grid BFS, KMP, prime counting | 15 |
| PyPy | Fenwick range sums, minimum spanning tree, bipartite matching | 15 |
| JavaScript | Longest common subsequence, sorted upper-bound queries, longest increasing subsequence | 15 |

The IOI and ICPC entries use original contest-format input families and the repository's standalone solutions. The other entries span graph searches, string processing, data structures, combinatorial optimization and numerical work. Each input includes a checked answer. For example, the bipartite graphs include an equal-size matching and vertex cover, and the polynomial oracle packs coefficients into an integer with enough spacing for carry-free multiplication. The exported source paths retain their original filenames. A judge can rename sources to the entry filenames its compilation API accepts.

Run these commands from this directory with Python 3.10 or newer. The exporter requires a fresh destination and checks the generated manifest against the checked-in registration. The local validator needs C++20, Rust 2024, Java (21 for the judging workload), Erlang, PyPy and Node. It compiles the twenty registered sources and requires successful exit and exact stdout on every case.

    python3 corpus.py | cmp - manifest.json
    python3 corpus.py --export /tmp/durante-hundred
    python3 verify.py /tmp/durante-hundred

The largest input is 3,730,132 bytes and the largest expected output is 700,227 bytes. Each record represents one algorithm/input pair irrespective of how many workers or reference repetitions consume it.

## Independent input cohort

The validation namespace `durante-global-clock-hundred-validation-v2` supplies another 100 inputs over the same twenty submissions, algorithms, size levels and languages. Each case derives its generator seed from the namespace, problem and level. The market generator also derives its underlying frontier from that case's seed. All 100 validation input hashes are distinct from all 100 original hashes. The default namespace retains the exact original registration. [Validation manifest](validation-v2.json)

    python3 corpus.py --seed-namespace durante-global-clock-hundred-validation-v2 | cmp - validation-v2.json
    python3 corpus.py --seed-namespace durante-global-clock-hundred-validation-v2 --export /tmp/durante-validation
    python3 verify.py /tmp/durante-validation --manifest validation-v2.json

An arbitrary new seed namespace can generate further inputs. To verify such an export independently, first save the manifest generated without `--export` and pass its path to `verify.py --manifest`.
