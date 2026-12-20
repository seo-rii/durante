# Can compilation or fewer block scans reduce child CPU time?

None of the five alternatives met the threshold for a larger test.
The [scan patch](probe/translation-scan.patch) won on 55 of the 72
inputs, but reduced total CPU time by only 0.39%. An optimization
for binary size increased CPU time by 4.40%.

## Measurement

Both comparisons used the 72 [change cases](CHANGE_PRESSURE.md)
and the v15r1 runtime. We kept ASLR, normal dispatch and the public
time conversion. The timer measures child user and system CPU time,
including startup and reporting. All programs had to produce the
registered answers. These are exploratory measurements on one shared
host. Compare each candidate to its own control within a row.

| Candidate | First CPU | Second CPU | Total | Median per case | Faster cases | Paired 95% interval for total change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `-O2` | −1.68% | −0.11% | −0.90% | +0.04% | 34 | −3.32 to +1.05% |
| `-Os` | +2.07% | +6.76% | +4.40% | +2.05% | 22 | +0.07 to +9.03% |
| Less inlining | −0.68% | +0.44% | −0.13% | −0.13% | 37 | −3.57 to +2.55% |
| Less alignment | −1.63% | +3.43% | +0.88% | +0.48% | 30 | −2.88 to +4.60% |
| Skip inapplicable scans | −0.32% | −0.46% | −0.39% | −0.78% | 55 | −0.93 to +0.17% |

Sum all repetitions for each case before comparing costs. Resample
72 cases with replacement 10,000 times, keeping the measurements for
both CPUs and every client together. The percentile interval describes
sensitivity to the mix of these cases. It cannot account for changes
in host load or differences between machines. Require at least 1%
less CPU on **each** CPU, a median ratio below one and a negative
upper endpoint before advancing.

### Compiler options

Build the [signed loop client](https://github.com/seo-rii/durante/commit/6cd66e3db40e138cd0a357b44b2f8e7b18874668)
in release mode with `-DNDEBUG`. Compare `-O3` with the first two
options in the table and with two variants of `-O3`. One adds
`-fno-inline-functions -fno-inline-small-functions`. The other adds
`-fno-align-loops -fno-align-jumps -fno-align-labels -fno-align-functions`.
The text size fell from 374,814 bytes at `-O3` to 236,528 at `-Os`.

Visit cases in increasing order of the SHA-256 of their names on CPU 1
and decreasing order on CPU 3. For each case rotate the five builds
through five rounds. Reverse the within-round order on CPU 3. Every
build occupies each position once per case per CPU. The 3,600 launches
include five observations per client, case and CPU.

### Static scans

Use the [motion client](PAIRED_UPDATES.md) before and after applying
the patch to its source at [a53e74c](https://github.com/seo-rii/durante/commit/a53e74cf2b261bfbea3789f3d760415942624551).
Reuse the read, store and floating-point counts from the first scan
of each block. Skip analyses that cannot match. The second version
still has to check for conversions, guards and register liveness.

As a separate check, decode the text sections of the 280 earlier
executables in address order. End each block at a control transfer,
system call, interrupt, decoding failure or 64 instructions. The two
versions produced identical descriptor streams and saved-register
choices across 12,828,429 blocks and 59,984,955 instructions. Both
skipped 287 undecodable bytes. This static check cannot establish
equivalence for every block that a live runtime might form.

On CPUs 0 and 2 use the same ordering of cases as above. Alternate
ABBA and BAAB for six rounds on every case, with the opposite starting
order on the second CPU. The control consumed 169.840 CPU seconds
and the patch consumed 169.178 over 3,456 launches in total.
No paired run crossed a decision boundary at any of the eight
registered deadlines, including comparisons within one client.

## Replay

The [timing archive](translation-times.json.gz) contains the client
digests, order and raw child CPU times for both comparisons. The
[replay](trial_translation_cost.py) checks the registration and
every position before computing the paired intervals.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_translation_cost
python3 -B -m experiments.locality.trial_translation_cost
```
