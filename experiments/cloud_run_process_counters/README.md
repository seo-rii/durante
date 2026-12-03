# Linux perf counters on a Cloud Run Gen2 service

On December 3, 2026, one private Cloud Run Gen2 instance in Seoul returned `ENOENT` (2) for all six generic hardware events requested by its own thread. The Linux software task clock opened and counted both fixed workloads. This instance supplied no retired-instruction, branch-miss or cache-miss measurement for a judging clock. [Source and instance receipt](result.json)

| Requested event | Result |
| --- | --- |
| CPU cycles, retired instructions | Both returned `ENOENT` |
| Branch instructions, branch misses | Both returned `ENOENT` |
| Cache references, cache misses | Both returned `ENOENT` |
| Software task clock | Counted 5.936 ms on the integer recurrence and 19.775 ms on the memory walk |

The ordinary thread CPU clock measured 5.917 ms and 19.727 ms during the same two counted executions. The task clock provides CPU time. The hardware results describe this single x86-64 instance on Linux 6.18.60. Linux documents `ENOENT` as a possible result for unsupported generic events. Google documents Gen2’s Linux compatibility and the container’s restricted access to hardware. [Linux perf event ABI](https://man7.org/linux/man-pages/man2/perf_event_open.2.html) · [Cloud Run execution environments](https://docs.cloud.google.com/run/docs/configuring/execution-environments) · [Container runtime contract](https://docs.cloud.google.com/run/docs/container-contract#security)

## Reproduce the observation

Run `python3 -B probe.py` on x86-64 Linux to query the current thread. The probe requests counting mode with `pid=0`, `cpu=-1`, no group, inheritance disabled, and kernel and hypervisor events excluded. The arithmetic recurrence and strided memory walk have fixed checksums. Each successfully opened event records the raw count, time enabled and time running for both workloads. [Measurement source](probe.py)

The Cloud Run trial used the existing digest-pinned image in the receipt to supply Python. Its service command was `python3 -B -c`, with the UTF-8 contents of the measurement source and `--serve` as its two arguments. Set Gen2, one vCPU, 512 MiB, concurrency one, one maximum instance and startup CPU boost disabled. An authenticated GET on `/measure` returns the process’s cached result. The anonymous request returned 403. After deletion, independent Cloud Run API queries returned 404 for both the service and its sole revision. [Settings and teardown](result.json)
