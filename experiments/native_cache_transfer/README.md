# Callgrind transfer result

The registered transfer gate failed. The private CPU1-pinned Milan run
retained all 92 enrolled cases. Sixty-five produced correct stdout and a
complete Callgrind event vector and 27 expired at their registered watchdogs.
Six of the 12 pilot cases timed out, so neither registered pilot clock could
be fit. There are no clock estimates for either 40-case holdout. The 80 test
cases remain in the denominator.

| Diagnostic | Within ±30% | Smallest worst relative error on qualified cases |
| --- | ---: | ---: |
| Simulated events, retrospective all-case fit | 25/92 | 50.7175% |
| Work volumes, retrospective all-case fit | 53/92 | 32.1387% |
| Simulated events, holding out each algorithm family | 23/92 | |

The retrospective fits use the same 65 completed cases for training and
evaluation. Their exact primal/dual certificates establish that neither
nonnegative model with the common launch intercept can put all 65 inside the
30% band. The family evaluation excludes each entire algorithm from its
training split. Timeouts count toward every applicable denominator.

Among completed cases, median Callgrind CPU cost was 96.99× the ordinary
reference, with a maximum of 132.67×. Median elapsed cost was 99.95×, with a
maximum of 133.42×. These ratios include the profiler process. The guest smoke
ran the same ordinary and Callgrind fixture as UID 65534 and returned the
expected stdout. Both independent verifications confirmed the guest and boot
disk were deleted, and the temporary SSH key was removed.

[Original registration](protocol.md) · [Previous startup failure](failed-acquisition/README.md)
· [Scoring results](results.json) · [Capacity certificates](capacity.json)
· [Artifact and exit-status hashes](evidence/sha256.json)

## Replay

The public transport binding records the paths and SHA-256 values as separate
fields. The host audit binds the original serialization. Both encode the same
transport-script digest.

Run these commands from this directory. The proof replay verifies the
published coefficients with exact arithmetic.

```sh
python3 audit.py evidence/raw.tar.gz evidence/events.json evidence/references.json
python3 score.py evidence/events.json --references evidence/references.json --proofs results.json
python3 capacity.py evidence/events.json --references evidence/references.json --proofs capacity.json
```
