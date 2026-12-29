# Starting the CLI with checked Python bytecode

The [local command](TRIAL_RUN.md) used **26.0% less CPU** for one
executable and one input when its Python modules were compiled in
advance. With eight inputs in one command the saving was 3.4%.
The Aonohako worker runs the client without this Python launcher.

## Costs

Each row compares two sets of 256 fresh guest processes. The first
value uses Python source files alone. The second uses the same files
with a checked-hash bytecode cache. Times are sums in seconds on a
shared host.

| Inputs per command | Commands per set | Total CPU | Guest CPU | Other CPU | Elapsed |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 256 | 79.80 → 59.07 | 29.00 → 28.32 | 50.80 → 30.75 | 552.62 → 406.54 |
| 8 | 32 | 37.04 → 35.77 | 28.56 → 29.70 | 8.48 → 6.07 | 230.71 → 235.12 |

Subtract the reported guest CPU from each command's CPU cost to get
the other CPU time. It includes startup, file checks and processing
the results. This cost fell on all 144 matched groups. Keep both
repetitions together within each CPU and input selection. Total CPU
fell on 127 of 128 single-input groups and 13 of 16 eight-input groups.
The median savings per command were 76.75 and 72.29 ms.

The eight-input runs took 1.9% longer in aggregate. Guest CPU increased
4.0% on that set and decreased 2.4% on the single-input set. The results
support reducing the launcher's CPU cost. They give no evidence of a
consistent reduction in guest cost. The elapsed column sums individual
command durations, including time spent waiting for a CPU. The two
experiments overlapped. The cost of building the cache once is excluded.

## Measurement checks

All 1,024 guest records matched their registered executable, stdin and
stdout. Replaying the counters reproduced both estimates. Pair the
first run with the first run and the second with the second. Compare
each worker projection with 12 deadlines from 1 through 2,048 ms in
powers of two. Equality passes. Also compare the two repetitions within
each configuration.

| Inputs | Equal estimates | Changed decisions between configurations | Changed decisions on repeat |
| ---: | ---: | ---: | ---: |
| 1 | 118 / 256 | 0 / 3,072 | 0 / 3,072 |
| 8 | 116 / 256 | 0 / 3,072 | 0 / 3,072 |

ASLR stayed enabled. Different estimates can cross a limit closer to
them. Agreement on this grid only checks the impact of changing the
launcher. Judging accuracy requires separate native votes.

## Prepare a local copy

From a trusted Durante checkout, use Bash and GNU cp with a new directory
on disk. Copy just the CLI dependencies, then compile the 13 Python
files. The cache records a hash of each source. Python can read it with
`-B` while avoiding other writes. The example uses the same interpreter
for compilation and measurement. Keep the copied sources and bytecode
together.

```bash
root=$(mktemp -d "$PWD/cli.XXXXXXXX")
cp --parents collect.py tests/{concurrent_spawn,fixtures,live_work_client}.py \
  experiments/{overhead,time_features,tls_live_entry/bench}.py \
  experiments/locality/{benchmark,default_model,score_native,trial_meter,trial_run,worker_clock}.py \
  experiments/locality/model.json "$root"
python3 -I -S -B -m compileall -q -j 1 -f --invalidation-mode checked-hash -s "$root" "$root"
PYTHONPATH="$root:$root/tests" python3 -B -S -P -m experiments.locality.trial_run \
  --drrun "$DR" --client "$CLIENT" --elf ./Main --case a.in a.out --limit-ms 32
```

The launcher still verifies the runtime and checks every guest's
output. Keep the normal working directory and trusted-program
requirements in [the CLI instructions](TRIAL_RUN.md).

## Replay

The [comparison](trial_cache_cost.py) uses all 64 cases in
[price-flow](trial_price_flow.py), with four builds per problem.
Run each build once per input and once on all eight inputs in a single
command. Sort the 72 selections by the SHA-256 of their names. CPU 1
alternates ABBA and BAAB with A denoting source alone. CPU 3 reverses
the order of selections and swaps A and B. Both configurations use
one job and a reporting limit of 32 ms.

The captures pin the two directory digests, the
[checked remapping client](https://github.com/seo-rii/durante/commit/07d0878761139af4e671a8e4ef72dbfbcd71a5fb),
the v15r1 core and the model. Both used CPython 3.11.2 on an AMD
EPYC 7B12 with Linux 6.1.0-59-cloud-amd64. Measure user and system
time from the change in `RUSAGE_CHILDREN` and elapsed time from
the monotonic clock. Run the offline checks from the Durante root.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_cache_cost
python3 -B -m unittest experiments.locality.test_trial_cache_cost experiments.locality.test_trial_elf_cost
```
