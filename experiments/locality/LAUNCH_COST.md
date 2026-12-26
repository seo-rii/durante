# Where does time go on a short run?

The [matched native controls](CLIENT_HISTORY.md) show a high
metering ratio on short inputs. An earlier
[invocation study](invocation.py) compared two plain clients with
fixed address layouts. This check uses the installed v15r1 runtime
and client with normal ASLR and the same child timer as the direct
comparisons. The aim is to separate the cost of running under
DynamoRIO, collecting a report and maintaining a live clock.

## Protocol fixed before collection

Use all 64 [reuse cases](trial_saved_update.py), including both
algorithms, both compilers, all input sizes and both distributions
on each of two problems. Verify every binary, input, output,
runtime, timer and library against the registered hashes.

1. Run the program natively.
2. Run under the installed engine with no client.
3. Add the installed v15r1 client with REP accounting.
4. Add the live work page to the same client.

The list describes the configurations. Rotate four permutations
within each case so each configuration occupies each position once
and each ordered pair occurs once in adjacent positions within a
permutation. Reverse both cases and launches on CPU 3 compared with
CPU 1. Keep all 2,048 launches. Compare wait4 CPU time, separating
user and system time, and show both CPUs. Report the median of
paired case differences alongside the difference of means.

These are whole process measurements on a shared host. The engine
comparison includes both startup and execution. The client can
change translation and the code cache. A live clock can use a
different instrumentation path. Differences are net changes in
observed cost and can be negative. They are not exclusive timings
of individual functions. No prices or verdicts depend on this test.

## Results on the installed client

All 2,048 executions matched their expected output. The following
figures are mean milliseconds of child CPU time per execution.

| Cases | Native | Engine | Client | Live clock |
| --- | ---: | ---: | ---: | ---: |
| CPU 1 | 12.235 | 58.194 | 117.150 | 121.380 |
| CPU 3 | 14.023 | 56.835 | 112.491 | 113.466 |
| Both | 13.129 | 57.515 | 114.821 | 117.423 |
| User time, both | 11.835 | 47.272 | 97.382 | 99.989 |
| System time, both | 1.294 | 10.243 | 17.439 | 17.434 |

The mean increase over native execution was 104.294 ms. Of that,
44.386 ms appeared under the engine alone, another 57.306 ms on
collecting a report, and 2.602 ms on adding the live clock. The
medians of the 64 paired differences were 45.140, 44.884 and
0.301 ms respectively. Adding the clock was faster on 30 cases.
Its small mean increment varied between 0.975 and 4.230 ms across
the two CPUs. These results give little reason to weaken live limit
checks to save time.

The scale matters. Here each row combines eight cases and 64 launches
per configuration, with the same binaries at every size of a problem.

| Problem | Size | Native | Engine | Client | Live clock |
| --- | ---: | ---: | ---: | ---: | ---: |
| recency | 512 | 8.47 | 49.37 | 95.05 | 98.54 |
| recency | 8,192 | 10.03 | 53.41 | 97.23 | 101.18 |
| recency | 131,072 | 16.35 | 56.14 | 108.75 | 111.32 |
| recency | 524,288 | 33.85 | 78.62 | 140.92 | 139.32 |
| subsetweights | 1,023 | 1.64 | 45.88 | 79.97 | 82.02 |
| subsetweights | 8,191 | 2.57 | 43.51 | 84.99 | 83.37 |
| subsetweights | 32,767 | 6.47 | 50.22 | 104.24 | 103.42 |
| subsetweights | 131,071 | 25.65 | 82.98 | 207.42 | 220.23 |

The two smallest subset-sum sizes pay similar costs even under the
engine alone. On the largest size, adding the client costs another
124 ms on average. Speed measurements should include both short
processes and loops with substantial work. These direct times omit
the Aonohako request path and cannot predict full service latency.

## Reproduce

Run `python3 -B -m experiments.locality.trial_launch_cost` to verify
and summarize the saved recordings without launching a guest.

Use the [v15r1 installation](V15R1.md) on a host with the
registered compilers. From the repository root, set `INSTALL` to
that directory and `TMPDIR` to a private directory on disk. Use
fresh outputs outside the checkout.

```sh
for cpu in 1 3
do
    taskset -c "$cpu" python3 -B -m experiments.locality.trial_launch_cost \
        --capture "$INSTALL" --cpu "$cpu" --archive "$TMPDIR/cpu-$cpu.json.gz"
done
```
