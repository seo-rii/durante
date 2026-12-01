# Local managed-runtime algorithm assay

Durante counted both short subset-sum and Euler-trail submissions on OpenJDK, PyPy and Node.js. Every one of the six counted Erlang invocations died with SIGSEGV on this host. All 24 native executions returned the registered output. The 18 completed counted invocations also returned the registered output and produced complete, valid process-tree aggregates. The failed invocations emitted zero stderr bytes and the reference collector reported invalid terminal accounting. The failure occurred with both inputs. Its cause is undetermined. [All 48 observations and executable hashes](local.json)

| Runtime | Input | Native CPU median (ms) | Counted CPU median (ms) | Counted / native |
|---|---|---:|---:|---:|
| OpenJDK 17.0.21.1 | Subset sum | 89.706 | 2068.566 | 23.06× |
| OpenJDK 17.0.21.1 | Euler trail | 106.205 | 2014.412 | 18.97× |
| Erlang/OTP 25, ERTS 13.1.5 | Subset sum | 293.841 | SIGSEGV, 3/3 | — |
| Erlang/OTP 25, ERTS 13.1.5 | Euler trail | 295.722 | SIGSEGV, 3/3 | — |
| PyPy 7.3.11, Python 3.9.16 | Subset sum | 51.958 | 617.438 | 11.88× |
| PyPy 7.3.11, Python 3.9.16 | Euler trail | 61.990 | 916.269 | 14.78× |
| Node.js 22.16.0 | Subset sum | 56.532 | 1414.929 | 25.03× |
| Node.js 22.16.0 | Euler trail | 56.192 | 1402.126 | 24.95× |

One Linux AMD EPYC 7B12 host supplied all the data. The driver and children inherited affinity to logical CPU 1. Each table cell uses three fresh processes in each mode. Times include VM startup and user plus system CPU of reaped children. Native and counted processes use the same arguments, binaries and input. The counted processes also run DynamoRIO and the Durante client with REP-byte accounting and the host CPUID. The chronological order for each case is native, counted, counted, native, native, counted. A failed run suppresses that case's ratio. These numbers measure local instrumentation cost on short inputs. A Cloud Run comparison, a GCE reference time and a grading-time error would each require different measurements.

The workload archive contains the compiled JVM and Erlang programs, interpreted programs, inputs and oracle output. It is shared with Aonohako's pinned-Milan study. This local machine had different JVM and PyPy versions. The SDK and client match Durante's page-tracking qualification. [Pinned Aonohako panel](https://github.com/seo-rii/aonohako/blob/395e86478589192632716761632d51fadb9c82d8/docs/durante/new-algorithm-milan/panel.tar.gz) · [Durante runtime change](https://github.com/seo-rii/durante/commit/36ebe9d7bcdee43f1d47997b587936e99aa410ca)

## Signal and REP telemetry in completed runs

A second pinned run used the packaged Erlang interpreter with the same two algorithm inputs and the same Durante core and client. The other three runtimes kept their normal execution modes. All 24 native processes and all 24 instrumented processes returned the registered output. Every instrumented process produced a complete aggregate. The aggregate also reported how many signals occurred and how often it encountered an unsupported REP operation. Older receipts omitted those fields and replay reports their quality as `not_recorded`. [All 48 fresh launches](quality.json)

| Runtime | Complete instrumented processes | Signals per launch | Unsupported REP entries per launch | Uninterrupted with full supported MOVS/STOS telemetry |
| --- | ---: | ---: | ---: | ---: |
| OpenJDK 17 | 6 | 1 | 125 | 0 |
| Erlang/OTP 25 interpreter | 6 | 0 | 0 | 6 |
| PyPy 7.3.11 | 6 | 0 | 0 | 6 |
| Node.js 22 | 6 | 0 | 526 | 0 |

The last column counts two necessary telemetry properties. It establishes neither a CPU-time conversion nor authority to judge. On this CPU, the JVM observed a signal on both registered programs and Node recorded unsupported REP operations on both. PyPy and the official Erlang interpreter returned uninterrupted MOVS/STOS telemetry on all six launches each. The Erlang result applies to the measured interpreter flavor. Each runtime received three fresh processes per workload and mode.

Replay this batch with `python3 -B assay.py --panel panel.tar.gz --evidence quality.json`. To collect the same four flavors, add `--beam-flavor emu` to the measurement command below and supply the packaged OTP root with `beam.emu`. The collector queries the emulator flavor at startup and records the executable and launcher hashes. This trial ran inside the private UTS namespace with the qualified hostname documented in the Erlang control.

## Reproduce

Run in this directory with Python 3.11+ on Linux. Download the archive once. The driver checks its SHA-256 before opening it.

```sh
curl -fL https://raw.githubusercontent.com/seo-rii/aonohako/395e86478589192632716761632d51fadb9c82d8/docs/durante/new-algorithm-milan/panel.tar.gz -o panel.tar.gz
python3 -B -m unittest test_assay
python3 -B assay.py --panel panel.tar.gz --evidence local.json
```

Replay exits 1 for the archived Erlang failures and prints per-case diagnostics. A complete passing panel exits 0. A new measurement requires an unused evidence path, the patched SDK with its build stamp, the client, and the four local runtime installations. The OTP root contains an `erts-*/bin/erlexec` directory. Use `--pypy-library-path` when running a relocated PyPy distribution.

```sh
python3 -B assay.py --measure --panel panel.tar.gz --evidence fresh.json \
  --sdk "$SDK" --client "$CLIENT" --cpu 1 --java "$JAVA_HOME/bin/java" \
  --erlang-root "$OTP_ROOT" --pypy "$PYPY" --node "$NODE"
```

## OTP emulator control

A separate paired control selected both emulator flavors from the same OTP installation. It repeated the two sealed programs under the private hostname `beam-study.invalid`, pinned to the same logical CPU with the same Durante SDK and client. The native processes returned the registered answers in all 12 runs. The packaged JIT still died with SIGSEGV in all six counted runs. The official interpreter returned exact output with complete, valid aggregates in all six counted runs. The launcher verified the active flavor through `erlang:system_info(emu_flavor)`. Both executable hashes match the earlier Aonohako comparison. [Control observations](beam-qualified.json) · [Interpreter build and earlier 15-case comparison](https://github.com/seo-rii/aonohako/pull/248)

| Emulator | Short input | Native CPU median (ms) | Counted CPU median (ms) | Counted / native |
|---|---|---:|---:|---:|
| Packaged JIT | Subset sum | 277.204 | SIGSEGV, 3/3 | — |
| Packaged JIT | Euler trail | 284.624 | SIGSEGV, 3/3 | — |
| Official interpreter | Subset sum | 186.800 | 1080.212 | 5.78× |
| Official interpreter | Euler trail | 195.341 | 1101.323 | 5.64× |

Replay the control from its archive or collect it with both emulators installed. The private namespace changes the hostname only for this control. The replay exits 1 because the JIT cells failed.

```sh
python3 -B beam_control.py --panel panel.tar.gz --evidence beam-qualified.json
unshare --user --map-root-user --uts sh -c 'hostname beam-study.invalid && exec "$@"' sh \
  python3 -B beam_control.py --measure --panel panel.tar.gz --evidence fresh-beam.json \
  --sdk "$SDK" --client "$CLIENT" --cpu 1 --erlang-root "$OTP_ROOT"
```
