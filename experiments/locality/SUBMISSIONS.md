# Would an entire solution pass?

Run from the repository root with the [registered trials](TRIALS.md).

```sh
python3 -B -m experiments.locality.trial_installed --all --submissions > submissions.json
```

Each scored problem has four builds with the same worker-eligible
inputs. The report lists counts per problem in `input_coverage`.
In the first batch, ranking retains 12 of 24 registered inputs and
islands 8 of 12. All 12 range_min inputs fall outside the worker
comparison, so this problem contributes no verdicts. Those 112
build/input cases are still available in the direct trials. For
each build apply **one per-input deadline** to every input. A single
timeout fails the submission. Summing times would answer a different
question. Every problem keeps all eight deadlines from its original
batch.

The [scorer](trial_submissions.py) reserves the first launch on each
CPU as two separate baselines. Use the other two launches on each CPU
as votes for each input. Four timeouts on any one input suffice to
reject a submission even if a different input has a split vote. Accept
only if every vote is a pass on every input. Otherwise leave the build
undecided. For simulated time take the maximum of the **first** readings
for a build on the same CPU. Finishing exactly on the deadline passes.
Never combine the fastest runs from different CPUs.

Report three denominators.

* A verdict counts each decided build on one problem at one deadline.
* A complete group requires decisions for all four builds. The entire
  set of passing builds must agree, including empty and full sets.
* A split group is complete and has both a pass and a failure. This
  excludes easy agreements at very loose or very tight deadlines.

## What could one clock fix?

On a split group let P be the largest predicted peak among the passing
builds, and F the smallest among the failures. If P ≥ F, a monotone
clock cannot separate these builds. Otherwise the admissible
multiplier on time lies in (deadline/F, deadline/P]. Count the largest
overlap of those intervals and the best result allowed by any common
nondecreasing function of time. These are optimistic bounds computed
after seeing the votes. No correction is applied to any prediction.
Native first-launch decisions use the actual worker verdicts, including
cases where a complete set of native peak times is unavailable.

## Successive frozen devices

The input set grows in each row. Use the comparison with the installed
worker on the *same* row to measure the practical gap. Adjacent rows
share many decisions, as do neighboring deadlines.

| Client | Problems | Verdicts correct | Missed / extra timeouts | Complete sets | Split sets | Ordered | One multiplier | Monotone |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Depth](DEPTH.md) | 34 | 982/1,056 | 74 / 0 | 205/245 | 26/49 | 46 | 40 | 43 |
| [Cursors](CURSORS.md) | 36 | 1,046/1,115 | 69 / 0 | 219/259 | 29/52 | 50 | 44 | 47 |
| [Resident](RESIDENT.md) | 37 | 1,082/1,145 | 63 / 0 | 229/262 | 32/53 | 51 | 46 | 48 |
| [Recurrence](RECURRENCE.md) | 39 | 1,142/1,205 | 62 / 1 | 242/278 | 33/53 | 52 | 46 | 48 |
| [Traversal](TRAVERSAL.md) | 43 | 1,257/1,330 | 73 / 0 | 264/307 | 35/60 | 59 | 52 | 54 |
