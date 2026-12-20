# Can one ordinary sample distinguish two scattered updates?

## Protocol before timing the two new problems

The [key layout experiment](KEYSLOTS.md) showed a case where the
installed worker gave identical reports for opposite native verdicts.
We inspected the four compiled loops after seeing those measurements.
Three had no address at block entry. Both the address recovery and
the extra distance check below were developed on those examples.
Keep their scores separate from evidence on other problems.

Use the same engine, v15r1 prices, public worker conversion and
sampling schedule throughout. The only experimental changes are
in the direct clients. Their measurements cannot authorize a verdict.
The Aonohako worker stays on its installed client. Retain ASLR and
the default dispatch. Do not use a problem name, input or language
to choose a counter or time conversion.

| Direct client | Source commit | SHA-256 of libdurante.so |
| --- | --- | --- |
| Signed loop | [6cd66e3](https://github.com/seo-rii/durante/commit/6cd66e3db40e138cd0a357b44b2f8e7b18874668) | `28f54edc7eadbf589f755bee984491ac214ccefc0be38434c902747aea44962a` |
| Recover one address | [4521d88](https://github.com/seo-rii/durante/commit/4521d881d668c3c9876b9f77a14de05a1edd7c8f) | `c3939c625d21e15f0166146b497883b81bf8e7eb90756f74541989f23391e2cb` |
| Also check motion | [62bce98](https://github.com/seo-rii/durante/commit/62bce98755db17f1807d3e834b3b38e2eadc60d0) | `95dd94838ca2ac4a50a2a5c8f93a23ac538bbd41674777610f75a8d0d337d712` |

For a conditional block with two scalar stores, match each destination
to a preceding load of the same width at the same address expression.
Only saved registers that survive through the branch can describe a
read at its successor. The first experiment supplies one missing
observation. The second uses both expressions and keeps any regular
observation already made at entry. It applies the existing indexed
distance bands after two consecutive long moves at one site, when the
current line is absent from the recent history. Fields less than 64
bytes apart share the charge. Neither version inserts a new callback
or reads application memory.

## Tests of transfer

Freeze the motion client before running the [registered comparisons](trial_update_pairs.py).
Use the signed loop client as the reference for every change. Run
the address-only comparison on keyslots only. Retain the installed
worker estimate as a separate reference on each eligible case.

* [Rainfall](rainfall.py) accumulates the preceding reported intensity
  times the elapsed interval at each weather station. Two 32-bit
  fields store the previous time and intensity. Compare packed and
  separate fields under cyclic and random visits. The oracle walks
  the events in reverse.
* [Credits](credits.py) totals the sum of squared balances after
  each transfer. One implementation updates the total at each step.
  Another weights each change by the number of subsequent balances
  it affects. The oracle sums each account's constant-balance
  intervals. Compare destinations among 16 hubs with destinations
  across all accounts.

Each problem uses four sizes, two visit patterns, two methods and
C++ and Rust. Check that the 64 cases share no binary or input with
any of the 2,306 previous cases. Include all cases even when a compiler
generates no matching pair. Do not adjust the client after inspecting
the new results.

Use native worker launches at the eight deadlines doubling from 2
through 256 ms. Run three times on each of CPUs 0 and 2. Reserve the
first reading as a control. Require all four subsequent votes to
agree on a case. Any unanimous timeout decides a submission, while
acceptance requires every input to pass unanimously. Exclude mixed
decisions and count them separately. Take the four later CPU times at
256 ms for the native mean. Compare all four estimates per client at
each deadline. Report both corrected and newly wrong decisions.

On CPUs 1 and 3 collect the two direct clients in opposite orders
with two readings per client and four native controls on each side.
Compare the larger of the two first-reading error factors per case,
counts within 1.30×, submission errors and total metered CPU cost.
Report the two problems separately. A win on the development inputs
alone gives no evidence of transfer.

Repeat the direct comparison on all earlier paired, branch, nearest
XOR and change cases. The original paired comparison has no surrounding
native controls. Keep the original worker references for the eligible
inputs and retain all the direct runs for the cost comparison. Check
both the original deadline grid and the [two runs at selected limits](WINDOWS.md).
Do not add the deliberately selected limits to the ordinary grid.
