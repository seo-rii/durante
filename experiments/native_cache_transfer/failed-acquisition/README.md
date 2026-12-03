# Startup failure on the first replacement guest

The replacement guest reached the collector and produced 92 registered receipts.
Valgrind exited with status 1 before starting each target. The image's `/tmp`
directory was unwritable to UID 65534, so Valgrind could not create its client
command-line file. The archive retains the original stderr and receipt for each
case. All 92 outcomes are unavailable and the acquisition supplied zero
counter vectors for fitting. The host and independent deletion checker exited
0 and verified that the guest and its boot disk were gone.

The next acquisition makes the guest's `/tmp` directory writable with sticky
mode 1777. A fixed native fixture verifies ordinary output and the exact
Callgrind invocation as UID 65534 before the registered campaign runs. The 92
inputs, reference measurements, schedule, watchdogs, event model and fitting
rules retain their original bytes and constraints.
