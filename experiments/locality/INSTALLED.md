# Running the installed v15 client in Aonohako

Use `python3 -B -m experiments.locality.trial_installed --all` for
the combined [Writeback comparison](WRITEBACK.md). The 24 batches
contain 1,660 cases and 6,640 installed reports. Add `--reports` to
export them without rescoring. Including 2,880 earlier worker reports,
the Go and Python simulators agreed byte for byte on 9,520 reports
under each of 13 deadline settings. See [repeatability](STABILITY.md)
for an independent check of the integer deadline boundaries.

## Original seven problems

For seven problems we sent the same registered program, stdin and
expected output used for the [native votes](TRIAL_LIMITS.md) to the
ordinary worker with `work_measurement` enabled. These are separate
requests with the 20,000 ms measurement budget. They do not share a
process with the native runs. The report identifies the installed
client with SHA-256
`646c37af4b04f3a82091aa32be9c06f624bd7a615fa8d5330c7040d67672860f`.

[Capture validation](trial_installed.py) checks the ordered request
hashes, worker and client identity, executable family, successful
completion, exact stdout, CPU accounting and counters. It rejects a
repeated response stream even across captures. There are 156 inputs
with two passes on CPU 0 and two on CPU 2. Each consecutive pair of
methods switches order between passes and between CPUs. We retained
all 624 measurements.

## Comparisons

At the highest native deadline of each study we held out the last
two successful native runs on each CPU for the reference. All cases
finished on all six native runs. Each first reading must match both
CPU references. A clear order requires the same faster method with
a factor of at least 1.25 on both CPUs. The time and ratio columns
require a factor no larger than 1.30 in either direction.

| Study | Clock | Clear order | Ratio | Time |
| --- | --- | ---: | ---: | ---: |
| [Streams](SEQUENCES.md) | First native | 10/10 | 44/48 | 90/96 |
| | Installed v15 | 10/10 | 29/48 | 28/96 |
| | Direct control | 10/10 | 30/48 | 27/96 |
| | Direct Feedback | 10/10 | 31/48 | 28/96 |
| [Sustained](SUSTAINED.md) | First native | 15/15 | 17/18 | 34/36 |
| | Installed v15 | 15/15 | 12/18 | 3/36 |
| | Direct control | 15/15 | 12/18 | 3/36 |
| | Direct Feedback | 15/15 | 12/18 | 3/36 |
| [Subsequences and connectivity](COMPLEXITY.md) | First native | 12/12 | 12/12 | 24/24 |
| | Installed v15 | 12/12 | 8/12 | 1/24 |
| | Direct control | 12/12 | 7/12 | 1/24 |
| | Direct Feedback | 12/12 | 4/12 | 4/24 |

The control is a local build of the installed source without the
source note. Its direct measurement environment differs from the
worker's. [Feedback](FEEDBACK.md) also changes how the client
records dependencies. All three use the same [prices](model.json).
A correct order alone does not establish a correct time or speedup.

At each deadline we compare with four unanimous later native votes.
The number of cases in which only one method passed is much smaller.
Missing either side of that decision counts as an error. The two
CPUs gave the same totals for the first installed prediction.

| Grid | Installed matches | Missed timeout | Extra timeout | Sole winner |
| --- | ---: | ---: | ---: | ---: |
| Streams, 2–256 ms | 708/754 | 44 | 2 | 0/6 |
| Sustained, 16–2,048 ms | 268/288 | 20 | 0 | 6/15 |
| Subsequences and connectivity, 16–2,048 ms | 181/190 | 9 | 0 | 10/16 |

The four estimates stayed within 1% on 154/156 cases. The largest
ratio was 1.023. The simulated decisions did not change between
repetitions on the registered grids. That repeatability coexists
with 75 disagreements with the unanimous references. The
instrumented requests used 40.58 CPU seconds in total. That
resource cost is excluded from the time calculation.

## Reproduce offline

From the Durante experiments checkout, with the companion Aonohako
checkout at `$AONOHAKO_ROOT`, write the reports once to a private file.
The JSONL records contain only the original measurement objects.

```sh
set -eu
python3 -B -m unittest experiments.locality.test_trial_installed
python3 -B -m experiments.locality.trial_installed > installed.json
tmp=$(mktemp -d)
trap 'rm -f "$tmp/reports" "$tmp/go" "$tmp/python" && rmdir "$tmp"' EXIT
python3 -B -m experiments.locality.trial_installed --reports > "$tmp/reports"
(cd "$AONOHAKO_ROOT" && go run ./cmd/durante-reference simulate \
    -report "$tmp/reports" -jsonl -limit-ms 16) > "$tmp/go"
python3 -B -S experiments/locality/default_model.py --report "$tmp/reports" \
    --jsonl --limit-ms 16 > "$tmp/python"
cmp "$tmp/go" "$tmp/python"
```

We also compared these 624 reports and all 2,880 earlier
[worker measurements](DEVICE.md) as one stream. The Python and
Go output matched byte for byte on all 3,504 reports with no
deadline, each of the eleven powers of two from 2 through 2,048 ms
and the largest unsigned 64-bit millisecond value. Both programs
produce diagnostics. Neither result grants a grading decision.

## Recollect on the same host

Use the registered worker, installation, container and toolchains
from [the worker protocol](DEVICE.md). The output directories must
be new. The two packet files require about 834 MiB together.

```sh
python3 -B -m experiments.locality.trial_installed --prepare "$OUT/packets"
for cpu in 0 2; do
  bash experiments/locality/capture_long.sh "$AONOHAKO_ROOT" "$INSTALL" "$IMAGE" \
    "$cpu" "$OUT/run-$cpu" --trial-installed "$OUT/packets/cpu$cpu.jsonl.gz"
done
```

The raw timing fields and stream hashes will differ on another run.
The offline reader deliberately requires the archived hashes.
