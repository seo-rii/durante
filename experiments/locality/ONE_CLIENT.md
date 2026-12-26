# One experimental client on both worker builds

The [historical comparison](CLIENT_HISTORY.md) and the
[ten-problem check](READY_CLIENTS.md) used different client revisions.
The [final access experiment](TERMINAL_ACCESS.md) measures an
incremental change. None of those comparisons measures one full
experimental client against the installed library on both sets
of inputs.

## Protocol before the common comparison

Fix the installed v15r1 library and the
[dependent access client](https://github.com/seo-rii/durante/commit/a1db5fecfa22f926577367c5b29f10341246edf0)
for **every** executable. Select the revision before examining its
direct results on the new problems. Use the ordinary Release build
and v15r1 runtime, ASLR, equal-length paths, live clock, original
sampling and one frozen worker conversion. No problem, language,
build, input size or time limit selects a different price or client.

Use all [15 registered schedules](trial_uniform_pairs.py) on CPUs
4 and 6. Each input receives ABBA on one CPU and BAAB on the other,
with reversed case order within each schedule. Keep every input,
including the 160 that lack historical worker verdicts.

| Reference | Problems with votes | Direct cases | Executables | Runs per client | Native controls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original worker | 75 | 2,380 | 312 | 9,520 | 6,656 |
| Target-ready worker | 12 | 384 | 48 | 1,536 | 6,144 |

Verify the recorded hashes of both client libraries, engine, model,
all 360 binaries, inputs and expected outputs. Require all 34,912
direct observations to be distinct. The two worker populations
share no program, binary or input. Retain each worker's own
installed estimates and native decisions. Report the two populations
separately. The target-ready results also separate the previous ten
problems from retail pricing and parcel balances. The latter two
problems share their worker observations with the incremental
comparison. They provide one transfer test.

* For accuracy, use the 2,220 eligible historical cases with
  their original deadlines. On the target-ready worker use all
  384 cases at eight original and four intermediate deadlines.
  Keep 256 ms intermediate controls out of the verdict totals.
  Compare the worker, direct installed and experimental estimates.
  Use all four predictions per input, aligned across the inputs
  of each submission. Only a value above the limit times out.
* Keep the mixed native votes and split predictions visible.
  Check the repeated native groups on the original server.
  On the target-ready server retain both native rounds separately
  and pool by input before deciding each submission. Report
  confirmed fixes and regressions against each baseline. Check
  how many new timeout predictions identify a confirmed late input.
* Report timing error and the best possible common multiplier
  and nondecreasing conversion without fitting new prices.
  Compare the 384 repeated experimental cases across the two
  direct studies to check whether gains repeat with a different
  paired control. Preserve all disagreements.
* Sum direct child CPU cost across the complete schedules. Give
  the median per-problem ratio and a 95% interval from 10,000
  whole-problem resamples. Compare against native costs only
  where the same CPU has the four controls on each side.
  Keep 1,964 historical inputs without such controls out of
  that ratio. Show the short inputs separately.

These are diagnostic recordings. Production uses the installed
client and native judging remains enabled.
