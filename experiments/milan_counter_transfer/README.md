# Two ordinary Durante builds on one pinned Milan CPU

Static C++ grid BFS and dynamically linked C++ tree DFS produced identical instruction, REP byte and REP entry counts in all **32 paired runs**. The latency bound also agreed in all 16 C++ pairs where it was enabled. The Rust grid BFS emitted the same answer on both builds but had a reproducible, mode-dependent instruction difference in all **16 Rust pairs**. Together the three workloads matched on REP bytes and entries in all 48 pairs. All 96 measured executions and six ordinary native controls produced their registered stdout. [Paired counts and timings](results.json) · [Raw reports](evidence/primary.tar.gz)

| Rust BFS input and mode | Baseline instructions | Candidate instructions | Candidate minus baseline | Difference relative to baseline |
| --- | ---: | ---: | ---: | ---: |
| Full, plain | 249,758,441 | 249,753,226 | −5,215 | −20.880 ppm |
| Minimal, plain | 537,895 | 532,680 | −5,215 | −9,695.201 ppm |
| Full, latency | 249,768,487 | 249,768,391 | −96 | −0.384 ppm |
| Minimal, latency | 547,941 | 547,845 | −96 | −175.201 ppm |

Within each input, mode and arm, all four instruction counts repeated exactly. The Rust latency estimate moved by −384 sixteenths of a cycle on both input sizes. The two arms changed the complete runtime bundle, including its supervisor, instrumentation client and DynamoRIO runtime. The equal absolute difference on a one-cell grid and the full grid is consistent with input-independent work in these observations. The minimal run includes program startup, parsing, one grid cell, output and exit. The experiment does not locate the difference in any specific routine.

An earlier comparison of separate GitHub-hosted CI runs found that the plain static C++ BFS count differed by 220,113 instructions between builds. The input and executable hashes matched in those CI artifacts. The difference did not recur when both bundles used the same guest, file paths and virtual CPU profile. The two experiments also differed in runtime environment and CPUID configuration, so the CI difference cannot be assigned to a single cause. [Baseline hosted run](https://github.com/seo-rii/durante/actions/runs/46228257466) · [Earlier integrated hosted run](https://github.com/seo-rii/durante/actions/runs/46230634850)

## Registered comparison

The baseline was the ordinary relocatable runtime bundle from PR #153 at `5a281843`. The candidate came from PR #112 at `c4336605`. Their GitHub build merge commits were `94017b32` and `d862041d`, respectively. The bundle manifests identify source trees matching those of the named PR heads. The two executable bundles were paired with the same three contestant ELF files from the #153 contest artifact. That artifact also provided the full inputs and independently checked answers. [Baseline bundle CI](https://github.com/seo-rii/durante/actions/runs/46228257431) · [Candidate bundle CI](https://github.com/seo-rii/durante/actions/runs/46231666575) · [Registration](https://github.com/seo-rii/durante/commit/c606fa97b3e85da3b1373d3ea7d684e895677cfa)

A single SMT-disabled Compute Engine `n2d-standard-4` guest used the AMD Milan CPU platform and Ubuntu 24.04. The guest pinned every command to CPU 1 and started it with address randomization disabled. The measured runs requested the x86-64-v2 profile. The collector moved each entire bundle into the same active directory between arms. Runner, runtime, client, input, contestant, report and records paths were identical between arms. Each target ran its full input and a minimal valid input, in plain and latency modes. Each cell used four alternating baseline/candidate pairs. The virtual profile option applies to the measured executions. [Frozen protocol](protocol.json) · [Guest identity and cleanup](evidence/guest.json)

Child CPU in the results is cumulative user plus system CPU for the launcher and its descendants. For full plain runs, the median was 305.9 vs 300.8 ms for static BFS, 268.5 vs 266.3 ms for Rust BFS and 1,285.2 vs 1,249.0 ms for dynamic DFS, baseline then candidate. The four repetitions on one guest give descriptive costs for these binaries. The panel did not run near a time limit or qualify a contest time policy.

## Reproduction

From this directory, run the unit tests and replay the complete published evidence.

```sh
python3 -B -m unittest -v
python3 -B replay.py --verify
```

To reconstruct the payload, download the original GitHub Actions artifact ZIP files into a fresh directory. GitHub grants artifact access to authenticated readers while the original artifacts are retained. The protocol records all three ZIP digests. The builder verifies their hashes, bundle manifests, source identities, file inventory, contestant binaries, input and answer identities. Supply paths that do not already contain the output archive.

```sh
mkdir /tmp/durante-counter-assets
gh api repos/seo-rii/durante/actions/artifacts/15295969964/zip > /tmp/durante-counter-assets/base.zip
gh api repos/seo-rii/durante/actions/artifacts/15297818965/zip > /tmp/durante-counter-assets/candidate.zip
gh api repos/seo-rii/durante/actions/artifacts/15297264353/zip > /tmp/durante-counter-assets/corpus.zip
python3 -B prepare.py /tmp/durante-counter-assets /tmp/durante-counters.tar.gz --registration /tmp/durante-registration.json
cmp /tmp/durante-registration.json registration.json
python3 -B replay.py --verify --payload /tmp/durante-counters.tar.gz
```

A new live collection requires the protocol's guest platform and the registered payload in an empty `/var/tmp/durante-parity` directory. Run `sudo taskset -c 1 /usr/bin/python3 -B guest.py` there. It writes the platform receipt and per-trial reports into `output/`. The standalone published replay uses the committed raw archive without access to GitHub Actions.
