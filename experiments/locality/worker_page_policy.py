"""Start the local density control with the selected process THP policy."""
import ctypes
import json
import os
from pathlib import Path
import sys


# Linux include/uapi/linux/prctl.h. Only this disposable process and
# its descendants are affected. The host setting stays untouched.
PR_SET_THP_DISABLE = 41
PR_GET_THP_DISABLE = 42


def configure(mode):
    if mode not in ("default", "small"):
        raise ValueError("unexpected page policy")
    libc = ctypes.CDLL(None, use_errno=True)
    control = libc.prctl
    control.argtypes = [ctypes.c_int, *([ctypes.c_ulong] * 4)]
    control.restype = ctypes.c_int

    def call(op, value=0):
        rc = control(op, value, 0, 0, 0)
        if rc < 0:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err))
        return rc

    if call(PR_GET_THP_DISABLE):
        raise ValueError("expected the default initial process policy")
    if mode == "small":
        call(PR_SET_THP_DISABLE, 1)
    disabled = call(PR_GET_THP_DISABLE)
    if disabled != int(mode == "small"):
        raise ValueError("page policy did not take effect")
    return dict(policy=mode, disabled=disabled, cpu=min(os.sched_getaffinity(0)),
                host=Path("/sys/kernel/mm/transparent_hugepage/enabled").read_text().strip())


def main():
    if (Path(__file__).resolve().parent != Path("/check") or len(sys.argv) != 2
            or len(os.sched_getaffinity(0)) != 1):
        raise ValueError("expected the dedicated pinned worker container")
    print(json.dumps(configure(sys.argv[1])), flush=True)
    os.execl(sys.executable, sys.executable, "-I", "-B", "-S", "/check/long_worker.py", "--capture-fixed")


if __name__ == "__main__":
    main()
