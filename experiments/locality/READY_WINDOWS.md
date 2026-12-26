# How much can the original deadlines hide?

## Plan before the intermediate native runs

The [two neighbor and tile problems](TESTED_PAIRS.md) and the
[two placement and sum problems](GATHER_STORE.md) each used powers
of two. Agreement at 16 and 32 ms leaves open how a submission would
behave between those limits. We chose this check after seeing both
sets of measurements. Treat all four problems as development data
here. Keep the two groups separate, with their original results intact.

Use 12, 20, 24 and 28 ms for **every** build and input. Reuse the
original 256 ms requests to measure drift only. Do not include
these controls in the four-deadline accuracy scores. Keep the same
16 executables and 128 cases. Use the same four previously recorded
estimates per client. Do not refit prices, select a client per problem,
interpolate native results or change the clocks of individual cases.

Run the [registered packets](trial_ready_windows.py) through the
[target-ready server](TARGET_READY.md) twice on CPUs 0 and 2. Each
round includes three native votes per CPU at each deadline. Keep the
first vote per CPU as a baseline and hold out the other two as the
reference. This gives 7,680 launches, including 1,536 controls.
Require distinct receipts and verify request, executable, answer,
server, CPU and run order before scoring.

Report the first, second and pooled references for each group. At
each limit a submission passes only if all reference votes pass on
all eight inputs. A timeout needs unanimous timeouts on at least one
input. Leave the remaining decisions mixed. Count wrong submission
and input decisions, distinguish false from missed timeouts and
check whether predicted late inputs were actually late. Compare the
unchanged installed worker to the paired direct clients with and
without the extra lookup. These runs cannot certify either client for
judging.
