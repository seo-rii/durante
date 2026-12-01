# Measuring Java contest CPU time

The collector compiles the selected contest problem once per Java profile,
then records native, Durante and large-budget runs in each round. It uses the
standard corpus's JVM flags, full input generator, output oracle, supervisor
commands and CPU affinity. Supply an SDK containing the patched runtime
and its matching client. The original collector and aggregation formula
come from [the Java timing study](https://github.com/seo-rii/durante/blob/76b01e2f3fddf437e0e2bcbe6f3998c4c5dd85f5/experiments/java_timing/run.py).


The [archived Java 21 samples](results.json) cover seven contest problems and
five rounds on a four-vCPU Intel Xeon host using CPUs 0 and 1. The ordinary
Java profile's geometric mean CPU overhead, calculated from each problem's
five-run median, was 19.94× native with the historical `main` runtime/client
pair and 8.22× with the historical `both` pair. Those labels refer to the
binary hashes in the archive. Each large-budget run used four times that
round's measured work. The collection measured completed executions and did
not measure decisions near a contest time limit. The existing summarizer
reproduces the [published aggregates](summary.json) byte for byte.
[Original measurement](https://github.com/seo-rii/durante/blob/1e377e82b3763a798c2c66a8474c8cbd852b91e9/experiments/java_timing/results.json)

```sh
study=experiments/java_timing
python3 -B "$study/run.py" --output results.json --rounds 2 --cpus 0,1 \
  --runner-bin target/release/durante --config main="$SDK,$CLIENT" \
  --lang java=main --lang java-cds=main --problem bfs_grid
python3 -B "$study/summarize.py" results.json --write summary.json --markdown
```

Native runs are shared by all configurations within one profile, problem
and round. The summarizer checks the problem set from the input hashes, the
configurations selected for each profile, and every zero-based round index
before computing CPU-time minima, medians or geometric means. A partial
checkpoint can be inspected in `results.json`. A summary requires one
successful, correctly answered run in each declared cell for every round.

## Contest counter agreement across the four builds

The same four runtime/client pairs also ran static C++, dynamic C++ and Rust submissions for the seven contest problems. Each configuration ran every cell once. In the three modes that completed, all 126 C++ comparisons with the historical baseline matched exactly on instructions, REP bytes and REP entries. In Rust, 42 of 63 instruction comparisons differed, with signed differences from −5,169 to +216 instructions. REP bytes and entries agreed in all 63. The original collector attributes the Rust variation to startup reading the process memory map. It did not measure time-limit accuracy. [Original collector](https://github.com/seo-rii/durante/blob/1e377e82b3763a798c2c66a8474c8cbd852b91e9/experiments/java_timing/parity.py) · [Archived observations](evidence/count-parity.json)

Run `python3 -B experiments/java_timing/verify_counts.py` from the repository root. The replay checks the configuration hashes against the timing archive, reconstructs all 189 completed comparisons and checks the stopped state for 63 half-budget comparisons. That mode recorded no final counters.

## Page tracking in the prepared runtime

On an AMD EPYC 7B12, tracking writable code a page at a time reduced median instrumented OpenJDK 17 CPU time by 59% on breadth-first search and 61% on Dijkstra. Both settings used the same prepared DynamoRIO binary and Durante client. The region runs supplied `-no_page_granular_writable_code` and the page runs used the runtime default. [Samples, runtime digests, flags and terminal records](evidence/page-tracking.json)

| Workload | Region tracking, median of 3 | Page tracking, median of 3 | Native, one run |
| --- | ---: | ---: | ---: |
| BFS on a 256 × 256 grid | 7.436 s | 3.079 s | 0.170 s |
| Dijkstra, 15,000 vertices and 45,000 edges | 8.173 s | 3.225 s | 0.193 s |

The process and JVM were limited to two logical CPUs. Each input had one native run followed by six instrumented runs in the order page, region, region, page, page, region. Each run used a fresh JVM. All 14 runs returned the independently calculated answer, and all 12 instrumented runs emitted a valid terminal record. These timings measure collection overhead. They provide no new reference for JVM time-limit decisions.

Two preliminary runs with shorter DynamoRIO command lines returned the correct BFS answer and then exited with code 40 during region-mode thread detachment. The table covers only the completed configuration, which used the same child-following, disabled-trace, VM-size and REP flags for both modes. The failed runs were excluded from the medians.

From the repository root, run `python3 -B experiments/java_timing/page_tracking.py` to verify the archived cases and timings. To repeat the executions on Linux with a JDK, use `--sdk PATH --client PATH --output FILE` with a prepared SDK and its built client.
