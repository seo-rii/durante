# Can sampled load addresses identify false accepts on successor graphs?

The existing address sampler distinguished the two pointer walks that exceeded the native 96 ms limit. The same rule also flagged four binary-lifting and rolling-jump combinations that passed all their native trials. On these fifteen solver/input combinations the rule would request 36 native confirmations in 90 judgments, the same number as Aonohako's completed-CPU check. The two rules select different successful submissions. All fifteen classifications were stable across three runs. [Per-cell results](results.json) · [Observed native judgments](https://github.com/seo-rii/aonohako/blob/877395d970bdf1941262ca29db623939bc6c8518/docs/durante/gce-v13-completed-successor/README.md)

We registered one rule before observing the new address samples. A program triggers if any eligible scalar load instruction in the main executable produces at least 1,024 sample pairs and at least 90% of its pairs are far. The sampler observes visits (1, 2), (1025, 1026), and so on, at each instruction. A pair is far when the addresses are at least two 64-byte cache lines apart. Native verdicts for these graphs were already public when we selected the question. All five static ELF binaries and the three inputs match the 96 ms qualification. The diagnostic ran alone, to completion, on CPU 1 of one fresh SMT-disabled GCE Milan guest. The native reference comprises three separate judgments on each of the two earlier pinned Milan guests. [Registered rule](https://github.com/seo-rii/durante/pull/155/commits/431a9e46a3e1c0c8fde0a0481d880dfbc4957c29) · [Sampler implementation](../access_sample/probe.c) · [Guest samples](evidence/guest.tar.gz) · [Guest lifecycle](evidence/cloud.json)

| Input | Pointer | Binary lifting | Rolling jumps | Cycle decomposition | Block jumps |
| --- | --- | --- | --- | --- | --- |
| Ordered | Clear | Clear | Clear | Clear | Clear |
| Permuted | Flag, native TLE | Flag, native AC | Flag, native AC | Clear | Clear |
| Five-component holdout | Flag, native TLE | Flag, native AC | Flag, native AC | Clear | Clear |

The pointer loop at ELF offset `0x3d28` loads the vertex used to address its next iteration. In all three repetitions it had 4 far pairs out of 12,256 on the ordered graph and 12,251 out of 12,256 on the isomorphic permuted graph. The holdout yielded 12,063 far pairs out of 12,066. Replaying the walk directly from the graph bytes, allowing every possible four-byte-aligned array position within a cache line, reproduced the visit and pair counts and the range containing each observed far count. In contrast, binary lifting and rolling jumps each had a site with 1,536 far pairs out of 1,536 on both relabelled graphs. These solvers build jump tables in passes, and each next table entry can be computed independently of the previous entry. A far address pair captures the access order. It does not establish a cache miss or a serial dependency. [Independent walk reconstruction](check_pointer.py) · [Pointer sample counts](evidence/pointer.json)

| Policy on the 90 correct-output judgments | Direct | Native confirmation | Baseline false accepts sent for confirmation | Confirmations with a native AC |
| --- | ---: | ---: | ---: | ---: |
| Completed-CPU guard, observed | 54 | 36 | 12 | 24 |
| Also confirm on sampled far addresses, retrospective | 30 | 60 | 12 | 48 |
| Replace the completed-CPU check with the sampled rule, retrospective | 54 | 36 | 12 | 24 |

The replacement would add 24 confirmations and remove 24 different confirmations from the observed routes. Both comparisons retain existing virtual-clock crossings. There were no crossings on these 90 submissions. Eighteen separate wrong-answer controls from the Aonohako study are outside this correct-output comparison. The 90 native labels cover 15 distinct solver/input pairs. Repeating the sampler used the same sampling phase, and the graph previously called a holdout was already known for this analysis. Neither hypothetical policy was timed or used to issue verdicts. These results do not support replacing the completed-CPU guard or charging every far pair as a fixed time penalty.

## Reproduction

Use the evidence directory from the Aonohako revision linked above. The published manifests use separate filename and SHA-256 fields. The packer reconstructs the exact JSON contained in the guest archive and checks its identity against the initial registration. The replay verifies the native archive hashes, the three ordinary judging arms, the diagnostic output, exact ELF and stream hashes, per-site counts and the frozen rule. Source packages for the executable/input overlay and runtime bundle are identified in [the Aonohako qualification](https://github.com/seo-rii/aonohako/blob/877395d970bdf1941262ca29db623939bc6c8518/docs/durante/gce-v13-completed-successor/README.md) and [the Milan bundle comparison](../milan_counter_transfer/protocol.json). The sampler matches the [original registered binary hash](../access_sample/protocol.json).

```sh
python3 -B -m unittest
python3 -B replay.py evidence/guest.tar.gz /path/to/gce-v13-completed-successor/evidence --verify
python3 -B prepare.py completed-successor.tar.gz base.tar.gz libaccess_sample.so payload.tar.gz > rebuilt-registration.json
cmp rebuilt-registration.json registration.json
python3 -B check_pointer.py payload.tar.gz evidence/guest.tar.gz > pointer.json
cmp pointer.json evidence/pointer.json
```
