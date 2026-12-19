# Choosing the fastest of four executables

[Footprint](FOOTPRINT.md) picked the worker's fastest executable on
**50 of 51 inputs with a clear winner**. Across all 271 inputs it chose
the exact winner 149 times. In 253 cases its choice cost at most 1.25×
the fastest native time on each CPU. A near tie between compilers can
change the winner while having little effect on the cost of the choice.

## What counts as a choice

[trial_ranking.py](trial_ranking.py) compares two methods built with
two toolchains. It verifies four distinct executable hashes, the same
stdin size and digest and the same expected answer digest. Each build
must keep its hash throughout the problem. Some problems use GCC and
Clang on the same source. Others use C++ and Rust, so changing the
toolchain can also change the language, library and implementation.

The [worker](trial_worker.py) must finish all three runs on both CPUs
at the highest deadline in the corresponding batch. A missing time
excludes the whole input from selection and the whole problem from
totals. Both campaigns had complete times for every worker input.
The [worker input restrictions](TRIAL_LIMITS.md) still apply.

Use two native references separately on logical CPUs 0 and 2 of the
same host, as in the [growth comparison](GROWTH.md). The worker
reference is the mean of runs two and three. The direct reference is
the median of the seven later native child runs. The worker includes
setup and sandbox entry. The [child timer](TRIAL_CLOCK.md) launches
the same executable directly. Score the first worker run, first direct
run, first control estimate and first candidate estimate separately
(`worker`, `timer`, `base` and `plus`).
Each choice uses one reading per executable per CPU. The candidate
uses the same [prices](model.json) on every input.

* For each CPU, select the executable with the smallest reading.
  Divide its **native reference time** by that CPU's fastest native
  reference time. If readings tie, take the largest factor among
  tied choices. Report the worse factor across CPUs. An exact choice
  has factor 1, including any true native ties.
* A clear winner leads on both CPUs and the runner-up takes at least
  1.25× as long on each. The clear column counts exact choices on
  that subset. The other columns include close races and disagreements.
* For a whole problem, sum times for each executable over all its
  worker inputs on each CPU **before** making the choice. This gives
  longer runs more influence. It allows one build per problem on
  each CPU, with the same tie and scoring rules.

## Selection results

| Candidate | Native reference | Group | Exact among clear | Exact overall | Within 1.25× | Worst factor |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Traffic | Worker | Input | 50/51 | 144/261 | 241/261 | 3.925× |
| Traffic | Direct | Input | 87/89 | 177/261 | 253/261 | 3.721× |
| Traffic | Worker | Problem | 7/8 | 20/29 | 27/29 | 2.928× |
| Traffic | Direct | Problem | 10/10 | 21/29 | 28/29 | 3.152× |
| Footprint | Worker | Input | 50/51 | 149/271 | 253/271 | 1.512× |
| Footprint | Direct | Input | 88/90 | 184/271 | 262/271 | 1.496× |
| Footprint | Worker | Problem | 7/8 | 22/31 | 30/31 | 1.354× |
| Footprint | Direct | Problem | 10/10 | 23/31 | 31/31 | 1.150× |

For comparison, the first native worker reading on Footprint's inputs
matched its later winner in 48/51 clear races and 139/271 overall.
It came within 1.25× in 252/271. The first direct reading against the
later direct times scored 89/90, 196/271 and 266/271 respectively.

[Traffic](TRAFFIC.md) and Footprint share 261 inputs. On just those
inputs Footprint came within 1.25× on 243 worker and 255 direct
comparisons. Its worst factors fell to 1.512× and 1.404×. At
16,777,216 [stations](PREFILLED.md), Traffic chose GCC with lazy
initialization. Both references favored Rust with eager initialization,
which Footprint selected on both CPUs. This case informed development.
The other ten inputs came from [two new problems](ARRAYS.md).

The [moving maximum](ROLLING.md) exposes a disagreement between the
clocks. At 14 million words both clients chose Clang's block scan.
It was fastest on the direct timer. The worker favored GCC's block
scan on both CPUs, with a worst cost of 1.489× for the Clang choice.
The same compiler choice accounted for the one clear miss on worker
problem totals.

## Pairwise checks

Each input yields six unordered pairs, two of each kind below. A clear
pair has the same faster build and a gap of at least 1.25× on both
native CPUs. A prediction needs the right strict order on both CPUs.

| Change | Traffic worker | Footprint worker | Traffic direct | Footprint direct |
| --- | ---: | ---: | ---: | ---: |
| Method only | 269/273 | 282/282 | 318/324 | 333/333 |
| Toolchain only | 187/193 | 191/197 | 240/248 | 246/257 |
| Both | 287/297 | 299/305 | 334/350 | 351/365 |

For example, on the direct clock with 524,288 [keys](PAIRCOUNTS.md)
and 16,777,216 possible values, Footprint chose a GCC frequency table.
Rust sorting was fastest. The choice cost up to 1.299× despite getting
all clear comparisons within one toolchain right. These pairs reuse
inputs and executables. The [change of winner test](SWITCHES.md)
checks the same two binaries across different inputs. Neither test
establishes agreement at a [deadline](TRIAL_LIMITS.md).

## Reproduce

From the Durante root, score the registered observations offline.
Omit `--brief` to inspect each choice, its exact factor as a fraction,
and both CPUs' lists of winners in the JSON output. The entry
`results.worker_later.inputs.cases` contains the worker input choices.

```sh
python3 -B -m experiments.locality.trial_ranking --traffic --brief
python3 -B -m experiments.locality.trial_ranking --footprint --brief
python3 -B -m unittest experiments.locality.test_trial_ranking
```
