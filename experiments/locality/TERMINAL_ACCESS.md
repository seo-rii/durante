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
