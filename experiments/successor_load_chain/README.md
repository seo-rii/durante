# Which sampled successor loads feed the next iteration?

In the original five solvers, combining a sampled far load with a static loop-carried address dependency identified the two known false-accept combinations and cleared all thirteen others. The same rule flagged every relabelled four-lane traversal on two new guests. All 24 of those native runs passed the 96 ms CPU boundary, with medians of 28.93–30.84 ms. A dependency in one lane can coexist with three other loads that the CPU can execute independently. [Results and native observations](results.json) · [Previous address-only rule](../successor_locality/README.md)

The rule first applies the earlier thresholds of at least 1,024 sampled pairs and at least 90% far pairs at one scalar-load site. It then looks for a full-width integer destination used in the address of that same instruction, preserved on a straight-line path to the next iteration of a backwards conditional loop. The conservative disassembler recognizes at most 24 instructions and 96 bytes. A missing witness means this rule has no evidence at the site. Repetitions must agree to produce a stable flag. The rule uses no site or solver identities. [Registered specification](protocol.json) · [Classifier and supported operations](chain.py)

| Panel | Comparisons | Flagged, over 96 ms | Flagged, within 96 ms | Clear, over 96 ms | Clear, within 96 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier five solvers, two boots | 90 | 12 | 0 | 0 | 78 |
| New two solvers, first boot | 36 | 3 | 21 | 0 | 12 |
| Same new solvers, repeat boot | 36 | 1 | 23 | 0 | 12 |

The earlier labels come from ordinary native AC/TLE responses. The new columns use uncensored child user plus system CPU from complete executions and a strict 96,000 µs cutoff. The probes did not run the HTTP judge, its active work clock or a live confirmation policy. These are six new solver/input combinations with six timing observations per boot. The run counts are not counts of independent programs. [Archived public controls](https://github.com/seo-rii/aonohako/blob/877395d970bdf1941262ca29db623939bc6c8518/docs/durante/gce-v13-completed-successor/README.md) · [Pinned guest collector](guest.py)

## Independent lanes

Both new C++20 executables sort queries by bounded step count and restore the original output order. The one-lane version completes each query before starting the next. The four-lane version advances four separate vertices in each loop iteration, then finishes the short remainders individually. The binaries came from the same source and compiler with different lane counts. They match the exact registered outputs and a separate binary-doubling oracle on twenty small cases. [Implementations](queries.cpp) · [Independent oracle](check_queries.py)

| Graph | One lane, native median ms (first / repeat) | Four lanes, native median ms (first / repeat) | One lane, native samples over 96 ms (first / repeat) | Flag per solver |
| --- | ---: | ---: | ---: | --- |
| Ordered | 29.98 / 29.98 | 12.60 / 12.55 | 0 / 0 | Clear |
| Permuted | 94.60 / 91.78 | 29.52 / 30.84 | 2 / 1 | Flag |
| Five-component | 94.60 / 90.77 | 28.93 / 29.69 | 1 / 0 | Flag |

On the two relabelled graphs the one-lane loop had one qualifying instruction and the four-lane loop had four. The earlier pointer solver had one, while the fast jump precomputation sites had no recognized recurrence. All classifications were stable. Across the new panel, the diagnostic consumed **2.90× / 2.94× native CPU** and **1.82× / 1.82× CPU under empty DynamoRIO**. Each guest ran all six permutations of native, empty DynamoRIO and sampler order. This cost includes startup and applies to standalone diagnostics. The experiment supplies no marginal cost measurement for a live Durante worker. [First guest samples](evidence/guest.tar.gz) · [Repeat samples](evidence/repeat.tar.gz)

## Registration and two parser corrections

The original remote registration fixed the rule, solver binaries, guest payload, thresholds, six permutations and all three inputs before target execution. The classifier compared relative load-site PCs with linked branch targets and rejected the `0x` target spelling that GNU objdump produces for the stripped static executables. The exact original implementation therefore flagged **none** of the 12 historical overruns or the 4 new native overruns. Correcting the coordinate system alone produced the same counts. The final parser accepts the prefixed form and normalizes its address; the table above uses this version. Replay runs all three exact implementations. Tests disassemble actual stripped static and PIE fixtures. [Original freeze](https://github.com/seo-rii/durante/commit/97468715df909360c44085bb17bcf6e53c89c9e4) · [Address normalization](https://github.com/seo-rii/durante/commit/cb130690f2dfc184ac52966c4a3e1e18f6af9edb) · [Operand spelling correction](https://github.com/seo-rii/durante/commit/b3ad13e5c17107526a3a94ee3324836c0f12c03f)

Both parser failures reproduce using the earlier pointer ELF alone. The address normalization was pushed after first-boot capture and before its trial values were analyzed. The repeat boot was created after that correction. The operand spelling was repaired after the first-boot analysis and after repeat capture, before inspecting the repeat measurements. The pre-analysis records contain timing and file identity only and cannot independently prove who read a file. The table above is a corrected analysis of registered data. Neither boot was collected prospectively with the final parser. A separate preparatory VM failed during host-side provisioning before any target launched and was deleted. Both measured VMs, the preparatory VM and their boot disks returned HTTP 404 on independent cleanup checks. [First lifecycle and analysis record](evidence/cloud.json) · [Repeat lifecycle and analysis record](evidence/repeat-cloud.json)

## Reproduction

Use the successor-locality payload from the prior study, the Aonohako functional-successor solvers directory containing its registered `common.hpp`, and the earlier completed-successor native evidence directory. The preparation used Debian GCC 12.2.0 (12.2.0-14+deb12u1), static x86-64-v2 C++20 builds and the flags in the script. GNU binutils 2.40 provided the disassembly. [Previous payload preparation](../successor_locality/README.md) · [Aonohako header](https://github.com/seo-rii/aonohako/blob/877395d970bdf1941262ca29db623939bc6c8518/docs/durante/gce-v13-functional-successor/solvers/common.hpp)

```sh
python3 -B -m unittest
build_dir=$(mktemp -d)
cp prepare.py guest.py queries.cpp protocol.json "$build_dir/"
tar -xOzf evidence/analyzers.tar.gz original.py > "$build_dir/chain.py"
python3 -B "$build_dir/prepare.py" /path/to/successor-locality.tar.gz /path/to/functional-successor/solvers chain.tar.gz > rebuilt.json
cmp rebuilt.json registration.json
python3 -B check_queries.py chain.tar.gz
python3 -B replay.py /path/to/successor-locality.tar.gz chain.tar.gz /path/to/gce-v13-completed-successor/evidence --verify
```
