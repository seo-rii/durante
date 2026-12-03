# Direct Durante counter transfer on 92 native submissions

The replacement AMD Milan guest completed all 92 registered C++ and Rust executions. Every stdout matched its oracle, and all direct instruction, latency and operand-byte measurements reproduced from the lifecycle records. The comparison uses each input's seven-run ordinary CPU1-pinned Milan median.

| Model | Repeat pilot | Longer held out | Shorter held out | All 92 |
| --- | ---: | ---: | ---: | ---: |
| Frozen pilot latency and operand bytes | 5/12 | 20/40 | 4/40 | 29/92 |
| Frozen pilot instructions or latency alone | 5/12 | 20/40 | 4/40 | 29/92 |
| Frozen pilot compute and memory overlap | 5/12 | 20/40 | 4/40 | 29/92 |
| Startup clock blended with the frozen counter estimate | 8/12 | 27/40 | 40/40 | 75/92 |

The table counts estimates within ±30%. The two-rate pilot fit assigned zero weight to operand bytes. Its worst error on the replacement panel was −98.50%. The blend fitted one weight on the original pilot and replacement short cohort, so the longer 40 are its transfer test. It missed 13 of those inputs, with a worst error of +148.44%.

The joint model combined instructions, latency, operand bytes, the archived startup estimate and a launch term with one set of nonnegative coefficients. The exact certificates bound the best attainable all-panel worst error to 51.22%, with 46/92 inside ±30% under the fitted model. Holding out each of the 12 entire problem families yielded 40/92 inside the band. These measurements do not qualify a common clock for time-limit verdicts.

The instrumented child CPU time was 96.87× the ordinary reference at the median across the panel. [Results and exact rates](results.json) · [Joint minimax certificates](joint_results.json)

## Acquisition and replay

The first guest exported the 12 pilot rows. Its VM and boot disk were subsequently verified absent. The next attempt failed during credential lookup after creation, and the VM and disk were deleted and verified absent before the replacement started. The replacement retained the same measurement protocol, runtime hashes, requests and per-case deadline. It ran on an SMT-disabled private Milan VM pinned to CPU 1. The final deletion check independently reported HTTP 404 for the VM and boot disk and verified removal of the disposable SSH key. [Acquisition attempts](evidence/retry.json) · [Final deletion](evidence/independent-deletion.json)

The published lifecycle archive retains the aggregate and process counter records for replay. The retry record binds the unfiltered acquisition archive and independent audit by SHA-256. The replay verifies the identities and request hashes against the registered manifest, rebuilds the counter aggregates and scores the frozen rates. The joint replay checks the rational primal and dual certificates.

```sh
python3 -B replay.py > /tmp/durante-direct92-results.json
cmp results.json /tmp/durante-direct92-results.json
python3 -B joint.py > /tmp/durante-direct92-joint-results.json
cmp joint_results.json /tmp/durante-direct92-joint-results.json
```

To regenerate the certificates with SciPy HiGHS, run `python3 -B joint.py --fit`.
