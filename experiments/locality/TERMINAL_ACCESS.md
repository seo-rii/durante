# When a lookup selects another word

[One client across ten problems](READY_CLIENTS.md) still missed
28 settled submission timeouts on two problems alone. The GCC
versions of `twostep` and `bucketpairs` both read a sequential
stream of keys. After a lookup, one reads another element of the
same table and the other increments a counter. A direct store was
already recognized in `batchjoin`.

The [change](https://github.com/seo-rii/durante/commit/a1db5fecfa22f926577367c5b29f10341246edf0)
allows a 32-bit lookup to supply an unmodified index for a final
32-bit read or unlocked counter update. Both accesses require
a stable base, a four-byte index scale and zero displacement.
Check the sampled key stream, back edge, line and page histories
as before. Only the second access is eligible for one existing wait.
The third establishes the dependency. Keep all prices, sampling
settings and worker conversion constants fixed. No extra clock,
thread-local slot or application memory read is needed.

A static check of 72 previously registered executable files decoded
14,292,063 instructions in their text sections without a decode
skip. Replaying the descriptor logic on short conditional loops
preserved six previous matches and found the two additional GCC
loops described above. This check does not establish how often the
loops run or whether their estimates improve.

## Protocol before measuring the pair

Use the [same two clients](trial_terminal_pairs.py) for every case.
The first client is the [stack reload revision](RELOADED_GATHER.md)
and the second adds the final read and update forms. Keep their
direct costs separate from the installed worker's CPU cost. Use the
v15r1 engine with ASLR, equal path lengths and live accounting.
Verify binary, input, output, model and library identities.

* Repeat all five direct schedules on the ten earlier problems.
  These are development results. Retain the original worker
  recordings and both native rounds on both grids. In particular,
  check the GCC direct loops and report changes outside them.
* Hold out [retail pricing](pricebook.py) and
  [parcel balances](parcelnet.py). Price orders via product
  tiers or a table of effective prices. Accumulate arrivals and
  departures at depots or combine them by station first. Verify
  all four implementations per problem. Collect worker responses
  for both problems before examining their direct estimates.
  Report their results separately even if the client has no effect.
* Use all 384 inputs with both reversed CPU orders (4 and 6),
  ABBA and BAAB, and four native controls on each side. The 9,216
  direct launches include 1,536 per client and 6,144 native controls.
  Report total child CPU time, problem-level resampling, per-case
  ratios and native overhead. The direct controls only measure cost.
* For accuracy use the [target-ready server](trial_ready.py) on
  CPUs 0 and 2. Keep all four installed and direct estimates. Use
  the same run index when taking the maximum over a submission.
  Pool native votes per input before deciding a submission. A
  predicted timeout must strictly exceed the limit. Check the
  exact input behind each corrected timeout and retain uncertain
  native calls and split estimates separately.
* Report the original eight limits separately from 12, 20, 24 and
  28 ms. The latter grid also includes a 256 ms control which
  contributes no additional decision. Report all corrections and
  regressions on each grid. Recheck the best possible common
  multiplier and nondecreasing conversion across the fixed suite,
  without fitting a new model.

This study cannot by itself authorize changing the judge.

## Results

**The new rule recovered 12 submission timeouts and introduced no
submission errors relative to the previous client.** Four corrections
were on the held-out price lookup. Parcel balances had the same
eight misses with either client. Each corrected submission had a
confirmed late input that all four predictions placed over its
limit. These are 12 decisions on three builds, with several limits
per build.

Across six schedules the worker supplied 61,440 distinct response
streams. The original grid contributed 1,536 installed reports
and two sets of 18,432 native runs. The intermediate grid contributed
11,520 native runs per round, including 4,608 timing controls across
both rounds. Every CPU source was `wait_rusage`. The direct experiment
verified the 9,216 separate launches on CPUs 4 and 6.

A follow-up static check on all 360 registered binaries found an
additional match in `pricebook/gcc-direct` and none on parcel
balances. In total the new rule kept six previous matches and
added one loop in each of the three builds with corrected
submissions. Neither rule matched the first 280 binaries in this
scan. The scan decoded 75,865,360 instructions in `.text` and
skipped 287 bytes on decoding failures, all in those first 280
files. This is a check on the decoded loop patterns. It cannot
exclude other paths at run time.

### Submission decisions

Each row below uses the pooled native votes. The last three columns
count unanimous errors. All were missed timeouts and no submission
prediction split. The first two columns of numbers account for every
combination of build and limit, including mixed native verdicts.

| Problems | Limits | Settled | Mixed | Installed worker | Previous direct | New direct |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Earlier ten | Original | 292 | 28 | 24 | 15 | 13 |
| Earlier ten | Intermediate | 155 | 5 | 78 | 55 | 49 |
| Two new | Original | 56 | 8 | 9 | 9 | 8 |
| Two new | Intermediate | 32 | 0 | 12 | 12 | 9 |
| All twelve | Both | 535 | 41 | 123 | 91 | 79 |

Before pooling, the previous and new clients missed 30 and 27
original limits in round one and 35 and 32 in round two. The
intermediate counts were 67 and 58, then 70 and 61. Pooling requires
agreement on an input. A submission can time out in each round with
different inputs yet remain unresolved when the rounds are combined.

The same three GCC builds improved at 20, 24, 28 and 32 ms.
The following estimates in milliseconds are for the global input
with 2,097,152 entries. All four readings agreed within each arm.
Each of these inputs timed out at 32 ms in both native recordings.
The exact late input can change across limits. At 28 ms on
`twostep`, only the local input at that size confirmed the
correction. Its estimate rose from 17.048301 to 55.368787 ms.

| Build | Previous | New |
| --- | ---: | ---: |
| `twostep/gcc-direct` | 17.005433 | 55.239447 |
| `bucketpairs/gcc-direct` | 16.787554 | 54.212328 |
| `pricebook/gcc-direct` | 17.595537 | 55.663306 |

The new client estimated more time on all 24 inputs of these
builds, even comparing its lowest estimate with the previous peak.
Six other inputs had disjoint ranges, four higher and two lower.
These were Rust builds of `lastowner`, `rerouting` and `shortspan`.
Their mean changes were smaller than 23 microseconds in magnitude.
Another 243 inputs changed within overlapping ranges and 111 retained
all four estimates. Direct launches used ASLR. A difference between
readings alone cannot identify which rule ran.

Among the 2,864 original and 1,435 intermediate input limits with
settled votes, the new rule corrected six and thirteen unanimous
errors respectively. There were no unanimous input regressions
relative to the previous direct client. One original input limit
had a split prediction with each client. The two 2 ms regressions
relative to the installed worker were the same as in the
[earlier ten-problem comparison](READY_CLIENTS.md#results-with-one-fixed-client).

### Common conversion and cost

Allow one conversion access to all the settled answers on both grids.
Even the best common multiplier still leaves 19 unanimous errors on
the new client. Any nondecreasing conversion leaves at least eight.
For example, `solidtiles/rust-rolling` passed at 32 ms with a minimum
peak of 19.740205 ms on `2048/bits`. At the same limit,
`batchjoin/rust-direct` timed out on `2097152/uniform` with a maximum
peak of 16.909473 ms. Each input set the peak for its build on every
run. A nondecreasing conversion that fixes the latter necessarily
rejects the former.

For each case take the worse of the two first predictions relative
to the mean of the four held-out native controls on the original
grid in round one. The 95th percentile error factor fell from
2.825 to 2.495. The median fell from 1.224 to 1.214. The number
within a factor of 1.30 rose from 236 to 249 of 384, including a
rise from 34 to 39 of 64 on the new problems. The installed worker
reached 218 and 34 respectively.

Metered CPU time rose from 157.505 to 159.456 seconds, **up 1.24%**.
The median increase per problem was 0.99%. The 95% interval from
10,000 resamples of twelve whole problems was +0.53% to +2.03%.
Two problems ran faster. On the two new problems together metering
cost increased 0.96%. The following ratios use the mean of sixteen
direct native runs per case and four runs per client. They exclude
the worker request path.

| Mean native CPU time | Cases | Previous / native | New / native |
| --- | ---: | ---: | ---: |
| Up to 4 ms | 178 | 32.69× | 33.11× |
| Over 4 through 16 ms | 112 | 10.38× | 10.46× |
| Over 16 ms | 94 | 4.32× | 4.39× |
| All | 384 | 7.72× | 7.82× |

Keep native judging enabled. The [common client study](ONE_CLIENT.md)
uses a fresh direct comparison with the installed library and reuses
these native results.

## Replay

From the study checkout, use the recorded inputs and both CPU orders.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_terminal_pairs \
  experiments.locality.test_trial_terminal_results
python3 -B -m experiments.locality.trial_terminal_results
for grid in original windows price-flow price-flow-windows
do
  python3 -B -m experiments.locality.operand_view --terminal "$grid" > "terminal-$grid.html"
done
```

The first two pages cover all twelve problems. The last two isolate
the new problems. The viewer can switch native rounds, change the
baseline, show each predicted timeout and export the filtered rows.
