# Measuring added work and distance from a deadline

A clock can charge a different amount for starting a process yet
still distinguish the same two algorithms. The tests below use the
original readings throughout. They fit no startup constant, slope,
language factor or problem adjustment. [The estimator](default_model.py)
does not receive size, method, problem or deadline.

## Added CPU time

[trial_growth.py](trial_growth.py) groups inputs by problem, binary
build and all parameters other than the registered size. It checks
that all successive sizes in that group are the original directed
pairs for both clients. The largest and smallest must have the same
executable hash in the worker requests. Report groups outside the
worker protocol and groups with censored endpoints separately.

For each CPU take the larger input's time minus the smaller input's
time. A reference increase must be positive on **both** CPUs. Count
a prediction with any zero or negative increase as a miss. A 1.30×
hit requires each positive predicted increase to lie between the
corresponding reference increase divided by 1.30 and that increase
multiplied by 1.30. A separate `levels` count requires all four
endpoint times to meet the same bound before subtraction.

* `worker_later` uses the mean of the second and third native worker
  runs at the highest limit on each core. All six must finish.
* `timer_later` uses the median of seven direct native child times per
  core. The first worker run, the first child time and the first
  reading from each client are scored separately.
* Values are kept in half-nanoseconds until display. The reported
  median clock difference is the median of worker minus direct time
  on matching programs, inputs and cores. Programs with more cases
  contribute more readings.

Small differences between two noisy measurements can have a very
large relative error. For example, on the [Arithmetic](ARITHMETIC.md)
set 231/232 eligible groups grew on both worker clocks. The first
worker run estimated the increase within 1.30× in 176 of these 231
groups, and the first direct clock did so in 145. Arithmetic had
82 hits and the control 65. Using the later direct clock as reference
instead gave 232 positive increases, with 103 hits for Arithmetic
and 90 for the control. A constant adjustment cannot change any of
those increases.

The two clocks cover different work. The Aonohako Linux helper
accounts for process setup and sandbox entry before the program runs.
The separate child timer uses a different path. Both use process
CPU time. The difference varies by run and workload. See
[TRIAL_CLOCK.md](TRIAL_CLOCK.md) and [TRIAL_LIMITS.md](TRIAL_LIMITS.md).

## Deadline margin

[phase_summary.py](phase_summary.py) reserves the highest limit to
measure CPU time. For each of the seven lower limits, each case
contributes once. Classify by the later CPU times at the highest
limit on **both** cores. To qualify at a factor of 2, for instance,
both CPU times must be at most half the limit, or both at least
twice the limit. Use the largest qualifying factor among 2, 1.50
and 1.25. A disagreement about the side of the deadline belongs in
the closest group.

The four later votes at that lower limit must agree. Count mixed
votes separately as `split`. Score the first two predictions, one
from each CPU, against the common decision. Even one wrong prediction
loses the comparison. Equality with the deadline passes. The regular
decision table instead includes the highest limit and scores each
CPU separately. A sole winner requires both the finish and timeout
for the two solutions at one limit.

Run from the Durante root to inspect results per problem, clock,
threshold and size axis.

```sh
python3 -B -m experiments.locality.phase_summary --feedback > feedback.json
python3 -B -m unittest experiments.locality.test_trial_growth experiments.locality.test_phase_summary
```

The shorter and longer deadline grids have separate summaries. These
margins use native reference data for evaluation only. They cannot
serve as a guarantee about a prediction on an unseen input.
