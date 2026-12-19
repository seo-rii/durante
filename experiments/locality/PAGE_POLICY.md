# When the same worker requests change outcome

The [Short replay](SHORT.md) found different winners on repeated native
runs. We kept the binaries, inputs, limits, worker and the first Short
estimates fixed. We changed the transparent huge page (THP) policy in
the local measurement process. Eight of 354 decisions with unanimous
reference votes in both conditions changed from accepted to timeout.
Two solution pairs switched order on both CPUs. Neither reversal
cleared a factor of 1.25 on both CPUs in both conditions.

## Worker measurements

The host reported `[always] madvise never`. The [launcher](worker_page_policy.py)
checked that it started with THP allowed. For the small-page run it
disabled THP with [PR_SET_THP_DISABLE](https://man7.org/linux/man-pages/man2/PR_SET_THP_DISABLE.2const.html).
That setting is inherited across fork and exec. The launcher read back
the process flag before starting [long_worker.py](long_worker.py).
The host policy stayed unchanged. The default flag permits large pages.
Neither flag reports actual page backing inside the worker.

CPU 0 ran default then small. CPU 2 ran small then default. Each run
used the same 48 registered cases, eight deadlines and three native votes
per case and deadline. The two later votes on each CPU must all agree
for a reference decision. We use their per-CPU mean at 256 ms as the
time reference when all six runs complete. All 48 cases qualified.
These are two schedules on one machine. Load, memory availability,
ASLR and run order can still affect them.

| Worker policy | Short within ×1.30 on both CPUs | Correct orders at ×1.25 | Correct decisions | Missed timeouts | False timeouts | Sole winners |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Default | 29/48 | 15/16 | 359/370 | 7 | 4 | 11/15 |
| Small | 26/48 | 19/19 | 352/363 | 10 | 1 | 14/21 |

Decision counts use the fixed [Joint projection](STARTUP.md). Each
column has the same counts for CPU 0 and CPU 2. The denominator for each
row is specific to that policy. The 354 common decisions include six
changes at 8 ms on Colors and two at 32 ms on Spans.

| Rust, dispersed Colors | Default CPU 0 / 2 (ms) | Small CPU 0 / 2 (ms) |
| --- | ---: | ---: |
| Histogram, 4,096 | 5.01 / 5.10 | 11.59 / 10.95 |
| Histogram, 262,144 | 9.34 / 8.79 | 16.56 / 18.13 |
| Merge, 262,144 | 14.56 / 12.44 | 13.92 / 14.23 |

For two positive times X ≤ Y the acceptable intervals at factor 1.30
overlap only if 100Y ≤ 169X. For 17 cases the intervals are disjoint on
at least one CPU, including 11 on both. A fixed value per case and CPU
must miss at least one reference on each such CPU. The interval test
also counts ordinary native variation. It cannot attribute each
difference to page policy.

## Direct memory control

[page_backing.c](page_backing.c) uses a fresh 2 MiB-aligned, 16 MiB
anonymous mapping for the same histogram work. The control records
process CPU time and faults separately for writes and reads, then checks
the mapping's `AnonHugePages` and RSS in `/proc/self/smaps`. Each CPU
runs six balanced sequences per size. Every layout and advice combination
occupies every position once. These 216 launches are separate from the
4,608 worker votes.

| 4,096 dispersed updates | Huge KiB in all six runs | Median minor write faults | Median write CPU 0 / 2 (ms) |
| --- | ---: | ---: | ---: |
| Default | 16,384 | 8 | 1.46 / 1.70 |
| MADV_HUGEPAGE | 16,384 | 8 | 1.57 / 1.64 |
| MADV_NOHUGEPAGE | 0 | 2,591 | 5.36 / 6.88 |

The observed difference in fault counts and kernel CPU work gives a
mechanism for the variation. We cannot recover page backing for the
earlier worker runs from this control. No worker feature, page policy,
program identifier or reference time enters the prediction. Native
judging remains authoritative.

## Reproduction

Run from the Durante root with the usual experiment Python path.
The offline replay verifies the [request registration](density-requests.json.gz),
per-CPU archives, worker metadata, distinct receipts, direct counter
reports, native fixture, answers and schedules.

```sh
python3 -B -m experiments.locality.trial_pages > pages.json
python3 -B -m unittest experiments.locality.test_{trial_pages,page_backing,trial_limits}
```

For a new experiment use the [local prerequisites](SHORT.md#reproduction)
and fresh output paths. The control expects Linux x86-64, the registered
toolchain and host policy, and the image and kernel used by the original
density run. Only run the first-party native fixtures.

```sh
taskset -c 0,2 python3 -B -m experiments.locality.page_backing --capture fresh-backing.json.gz
python3 -B -m experiments.locality.trial_limits --density --prepare fresh-requests.jsonl.gz
for cpu in 0 2
do
  (
    modes="default small"
    if [ "$cpu" = 2 ]; then modes="small default"; fi
    for mode in $modes
    do
      out="fresh-$mode-$cpu"
      taskset -c "$cpu" bash experiments/locality/capture_long.sh \
        "$AONOHAKO_ROOT" "$DURANTE_INSTALL" "$IMAGE" "$cpu" "$out" \
        "--density-$mode" fresh-requests.jsonl.gz
      python3 -B -m experiments.locality.trial_pages --pack "$out" \
        --policy "$mode" --cpu "$cpu" --archive "$out.json.gz"
    done
  ) &
done
wait
```
