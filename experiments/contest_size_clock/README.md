# Predicting whole-launch CPU across input sizes

A shared offset and scale, fixed from six older timings, predicted **16 of 18** new solver/input medians within 20% on **each of two Milan boots**. The original connectivity clock met that threshold on **3 of 18**. The new inputs cover three sizes of shortest paths, edit distance and bounded minimum coins. The six static C++ binaries and the Durante client are byte-identical to the earlier comparison. [Corpus and independent answers](corpus.py) · [Prior measurements](../operand_state_cost/direct/README.md)

| Frozen model | Within 20%, primary / repeat | Within on both | Median absolute relative error, primary / repeat | Worst error, primary / repeat |
|---|---:|---:|---:|---:|
| Connectivity cycles + bytes | 3/18 · 3/18 | 3 | 65.0% · 65.3% | 98.4% · 98.3% |
| Shared offset and scale, all six old cases | **16/18 · 16/18** | **16** | **8.2% · 11.7%** | 38.0% · 35.5% |
| Shared offset and scale, exclude the target problem's old cases | 12/18 · 10/18 | 10 | 13.1% · 14.6% | 50.1% · 49.7% |
| One scale per binary from its single old timing | 5/18 · 5/18 | 5 | 48.0% · 48.4% | 148.0% · 144.3% |

The original estimate W prices a static latency cycle at 0.127196 ns and a nominal operand byte at 0.049118 ns. The shared adjustment was **1.391722 ms + 1.021678 × W** when W is expressed in milliseconds. Its six calibration cases used the same binaries on earlier inputs and a different boot. Excluding both solvers of the target problem tests how much this calibration transfers to unfamiliar workloads. Each estimate above was fixed without any native timing from either new boot. [Frozen protocol](protocol.md) · [Primary results](results.json) · [Repeat results](repeat-results.json)

## Where the improvement comes from

All six small inputs completed in roughly 1.25–1.53 ms by the median on each boot. The original clock underestimated their duration. The shared adjustment put all six within 20% on both boots. The offset describes this whole-launch path, which includes process startup. These measurements do not isolate the cost of process creation from the solver's initialization or input processing.

The measured feature vectors had the same medians across boots in all 18 cases, while repeat/primary native CPU medians ranged from 0.940 to 1.024 (median 0.997). The two largest errors of the adjusted model persisted across boots and went in opposite directions:

| Case | Predicted | Native median, primary / repeat | Signed error, primary / repeat |
|---|---:|---:|---:|
| Large shortest paths, block8 | 34.00 ms | 54.86 · 52.67 ms | −38.0% · −35.4% |
| Large minimum coins, bundles | 129.14 ms | 105.39 · 105.60 ms | +22.5% · +22.3% |

For example, a 39 ms threshold lies between the shortest-path forecast and both observed native medians. This compares completed standalone CPU readings. An actual public verdict also depends on the controller, runtime envelope and registered clock policy. [Per-case comparison](comparison.json)

## What the smaller and larger inputs tell us

The three sizes keep graph edge density and weights fixed, use prefixes of two deterministic edit-distance strings with a fixed aspect ratio, and grow the coin denominations and target using the same construction. In an explicitly separate diagnostic, the two endpoint native medians for each binary anchor a straight line in W; the middle input's native time is held out. The table gives growth factors between endpoint medians and signed errors for the middle input.

| Solver | Work growth | Native CPU growth, primary / repeat | Middle estimate error, primary / repeat |
|---|---:|---:|---:|
| radix | 27.5× | 5.0× · 5.1× | +8.7% · +8.6% |
| block8 | 177.9× | 35.8× · 34.5× | +8.8% · +6.8% |
| block-myers | 75.3× | 2.0× · 2.1× | +0.1% · −4.5% |
| one-row | 260.6× | 26.9× · 28.3× | +1.0% · +0.3% |
| residue | 17.3× | 1.5× · 1.5× | −3.0% · −5.0% |
| bundles | 429.4× | 68.9× · 70.6× | −3.3% · −4.3% |

All six middle work values fell between their endpoints; all twelve interpolations were within 9%. This uses two native calibrations for the *identical executable*, so it does not provide a general submission clock. Across cells, the median ratio of combined-meter to native CPU was 47.5× on the first boot and 48.0× on the second. [Independent boot protocol](replication.md) · [Scoring code](score.py)

## Replay

Both private GCE guests ran the same registered, interleaved 144-launch schedule on CPU 1 with SMT disabled. The repeat was declared before primary timing rows were read. Each boot contributes five native launches and three instrumented launches per cell. Every launch produced the expected answer. The replay checks the CPU times, complete terminal counts, live records, original training inputs, guest identities, duplicate downloads and VM cleanup. [Primary journal](evidence/guest.tar.gz) · [Repeat journal](evidence/repeat/guest.tar.gz)

From this directory run:

```sh
python3 -B compare_boots.py
```

To verify the packaged binaries along with the checked-in records, add `--payload /path/to/size.tar.gz --previous-payload /path/to/direct.tar.gz`. The latter is the registered whole-launch package from the earlier study. To regenerate the size package and run the original ELFs against the independent reference answers:

```sh
python3 -B corpus.py /tmp/contest-size-inputs
python3 -B prepare.py /path/to/direct.tar.gz /tmp/contest-size-inputs /tmp/size.tar.gz /tmp/size-registration.json
cmp registration.json /tmp/size-registration.json
DURANTE_CONTEST_PAYLOAD=/path/to/direct.tar.gz python3 -B -m unittest test_corpus test_score
```
