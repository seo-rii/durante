# Do the worker decisions change with a different CPU baseline?

**All 60 submission limits settled on both builds kept their
verdicts.** Four more settled only on the original build. The
installed clock missed five of 64 on the original build and four
of 60 on the second. The missing fifth case is Rust records on
return intervals at 16 ms. Its native votes split on the second
build. The predicted decisions stayed the same on every pass.

[Aonohako PR 346](https://github.com/seo-rii/aonohako/pull/346)
starts measuring cgroup CPU when the target is ready. This local
comparison used the embedded helper without a cgroup per execution.
All 6,656 responses selected `wait_rusage` after subtracting the
baseline. These results check compatibility of the new server
build. They cannot establish accuracy for cgroup-based judging.

## Matched limits

Both servers ran the 64 registered [return interval and subset sum
inputs](SAVED_UPDATES.md) on CPUs 0 and 2. Each used 3,072 native
launches at eight deadlines and 256 ordinary v15r1 measurements.
Keep each build's native votes with its own reports. Exclude the
first native run on each CPU from voting. A submission times out
when any one input times out on all four votes. A pass requires
four passes on every input. Keep other outcomes mixed. Use one
ordinary measurement per prediction and repeat the comparison
four times.

| Original input verdict | Second build passed | Timed out | Mixed |
| --- | ---: | ---: | ---: |
| Passed | 346 | 0 | 11 |
| Timed out | 0 | 134 | 5 |
| Mixed | 2 | 0 | 14 |

| Original submission verdict | Second build passed | Timed out | Mixed |
| --- | ---: | ---: | ---: |
| Passed | 34 | 0 | 3 |
| Timed out | 0 | 26 | 1 |
| Mixed | 0 | 0 | 0 |

There were 480 input limits settled on both builds. The original
clock missed 22 of 496 settled input limits and the second missed
20 of 482. All stable errors were missed timeouts on return
intervals. The new recording stays outside the original
[75-problem totals](JUDGE_GRID.md#all-75-problems).

## Reproduce the comparison

From the Durante root, replay the checked-in archives or export the
256 reports from the second build. The replay pins each archive
and verifies request and method order, installation, output,
accounting, and distinct response hashes across both builds.

```sh
python3 -B -m unittest experiments.locality.test_trial_ready
python3 -B -m experiments.locality.trial_ready > ready.json
python3 -B -m experiments.locality.trial_ready --reports > ready.jsonl
"$REFERENCE" simulate -jsonl -limit-ms 16 < ready.jsonl > ready-16.jsonl
```

For the last command, set `REFERENCE` to Aonohako's
`cmd/durante-reference` executable. The estimates remain diagnostic.

| Aonohako source | Server SHA-256 |
| --- | --- |
| [Original](https://github.com/seo-rii/aonohako/tree/588393980f84a4fed7bb8b47919de13c00056395) | `e93b228c2c2bbec42c89474f95bb3cb0d4ad080cea0c10dc6c255322a86c529f` |
| [Target ready](https://github.com/seo-rii/aonohako/tree/b46cbb6ae711dbce015926399936633d43637830) | `3ac86fcc2f56422f81d31e40d4ac45f9e287da22a39df605d0fd3755329953f5` |

For a fresh capture, use Go 1.26.11 on Linux amd64, the
[v15r1 installation and image](V15R1.md#reproduce-the-installation-and-schedules)
and a checkout of the target-ready source at `AONOHAKO`. The
`--ready-` actions require the second digest. The existing
`--v15r1-` actions still require the first. Use new output paths.

```sh
python3 -B -m experiments.locality.trial_ready --group reuse --prepare ready.jsonl.gz
for cpu in 0 2
do
  for group in reuse-native reuse
  do
    taskset -c "$cpu" bash experiments/locality/capture_long.sh \
      "$AONOHAKO" "$INSTALL" "$IMAGE" "$cpu" "ready-$group-cpu$cpu" \
      "--ready-$group" ready.jsonl.gz
  done
done
```
