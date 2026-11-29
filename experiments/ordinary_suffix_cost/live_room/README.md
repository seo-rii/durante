# Sharing a live countdown load between checkpoint and charge

Removing one load per fast-path basic block reduced whole-CLI CPU time for one of the four full inputs. The candidate missed its preregistered threshold on both boots. The standard client keeps the common pre-branch checkpoint.

The candidate checks the high byte of the live countdown before loading the full value. On the fast arm it uses that value for both the relocation checkpoint and the decrement. On the cold arm a separate marker distinguishes a callback that has not charged from one that has completed. The candidate's instruction-boundary tests exercise both reachable arms, including resumption after the callback. [Candidate source and preregistration](https://github.com/seo-rii/durante/commit/ccf26995e2dbae30e38f074b66ba1793d78d2d3c)

Two independently booted Compute Engine n2d-standard-4 guests with AMD Milan ran the complete ordinary work-budget CLI pinned to CPU 1, one thread per core. Each baseline/candidate pair used identical ELF, input, runtime, CLI and client pathname, with arm order balanced across eight pairs and reversed across boots. The outcome is scheduled CPU time for the CLI and child processes. Each fresh process translated its own blocks and shared the guest filesystem page cache. [Protocol](protocol.json)

| Solver | Full primary | Full repeat | Tiny primary | Tiny repeat |
| --- | ---: | ---: | ---: | ---: |
| Edit distance, 16-bit full table | 0.981 | 0.982 | 1.006 | 1.011 |
| Edit distance, two rows | 1.001 | 1.010 | 0.999 | 1.015 |
| Coin change, amount first | 0.999 | 0.997 | 1.001 | 0.998 |
| Coin change, coin first | 1.001 | 1.003 | 1.004 | 1.005 |

Each number is the median paired candidate/baseline CPU ratio with ample budget. The adoption threshold required a ratio of 0.98 or less on three full workloads per boot and at most 1.05 on all ample workloads. Zero full workloads reached 0.98 on either boot. All eight ample workloads met the regression ceiling. The 16-bit edit implementation took less CPU in 15 of 16 pairs. The four fixed binaries and their inputs limit the scope of this result. [Cell medians and counts](results.json)

All 256 completed executions produced the expected output hash and the same instruction, MOVS-byte and STOS-byte totals per input on both arms and boots. All 128 tight-budget runs exceeded the work limit live. The exec traces place all 384 measured roots on CPU 1. CPU 1 recorded zero steal ticks on both boots. Cleanup receipts record deletion of both one-off VMs, their boot disks and temporary SSH keys. [Guest identities and cleanup](evidence/cloud.json)

## Reproduction

Run `python3 -B check.py --verify` in this directory to check the raw guest traces, CLI reports, digests and paired ratios. Pass `--payload /path/to/registered.tar.gz` to check the complete benchmark archive.

To recreate the package, build the release client from the baseline and candidate revisions in `protocol.json` and the registration link above with the same SDK 11.3 and CMake options as the parent experiment. Reuse its release CLI and registered edit and coin archives. From the parent directory, run:

```sh
python3 -B prepare.py "$edit_archive" "$coin_archive" "$baseline_so" "$candidate_so" "$cli" \
    "$new_payload_dir" "$new_archive" "$new_registration" --protocol-file live_room/protocol.json
cmp "$new_registration" live_room/registration.json
python3 -B live_room/check.py --verify --payload "$new_archive"
```
