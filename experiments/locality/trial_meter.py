"""Client identity and isolated child timer shared by individual and comparison runs."""
from contextlib import contextmanager
from pathlib import Path
import subprocess

from . import benchmark
from collect import require

PHASE = "f5845e1d2366d515e8d3b87609dfdad3bcc40b7c0ebd451a72d358095d7c2446"
ARITHMETIC = "689974fb0a6af11f3a83ec3a868234c2a8190d09e491ec3d11901ebec601b8a3"
FEEDBACK = "54ef2627196a8c26a0620c405288748b0210bc7e1a9197a69cfab4a3a5a0908d"
ROTATION = "00bcf6ba173b33e88eb337ffa677827f9c27e7bfecfbdd7dfae59f33092522fa"
TRAFFIC = "9c94f8e405cd85c990a94833e2a651c99362eca866a88f5ac7f1f1023243fc75"
FOOTPRINT = "226bacc04d2e7c5b40aefed0d10fde7615122bbd621540a2ca06906938e3d1a7"
OVERLAP = "19183834794e77cf7016741f3f186b5902ca535a2232e5b738a468a4b25497c4"
DEPTH = "d79ab26aa099f8b5d3f6354bc42c1cea1d56076a244ec2e944f20f0f378f3d79"
CURSORS = "431547246c99be27cfde33722a1a303b8ffd8a99f19bab9e1f416245350ed25a"
RESIDENT = "ee845dfccc070cc1e049edfdafc28dad92b84b87fa0bba39e9243ccee463fefa"
RECURRENCE = "5d9efd3fa22d0353ee73f3de295788193ac62760c01a295e2b26a091c491a912"
TRAVERSAL = "6d4bf517bc8817db9bbf5975c2713c3ec0ce6eb47f507ee58ee0ac0f522a5c51"
LAYOUT = "02f27a49b56eec4891e30243764403487eb99018ba05b0d4b6f1088d19bec46c"
ADDRESS = "4bf99b1cf5b15659f9bbea9102dccced1828c7068ed31db7eaf5d89b9053d270"
BRANCHES = "325968a21c0c402e8c22ea5c3970910de820d33ac8264fc82a7b861ee770e670"
WRITEBACK = "45b84e571277778fe7e89bd48235897173c665cf73744f4be38a8637de2c0820"
INDEXED = "9a49c21c567ffc6c7823a9c10ab5f4d6a1bbb258686ee5c004490810a3cbf1ba"
SHORT = "19c58518e35b148aab0f75500125cf7e2834465f7a2c1f26496f748e459cf2db"
DISPATCH = "985ec7ebfc2480d55f066aef074687b4f7f46c6095b51f82987698e55570e025"
TIMER = benchmark.EXPERIMENTS / "overhead_timer.c"
TIMER_SOURCE = "f4e696c26f28ea80e69606b701d9d092dada1cb67fbc7419ffba204e94dd45f1"
TIMER_BINARY = "609e9d25770ae4ea5fee078734a7795ce0fad4775f70ee7d0ae16cd9c32ae87c"
LONG_SOURCE = "ce08f1c9b42d54ffbdd0dda7d6ce8008b1d9619104657d0e2c9e683c574b008d"
LONG_BINARY = "86d933d80479d4abd97e8e9202c4274ec9c7b51a69ee2672bd897bcf3064e84c"
TIMER_COMMAND = ["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-std=c11"]


@contextmanager
def timer_owner():
    """For a dedicated capture process with no unrelated child processes."""
    libc, previous = benchmark.overhead.own_subreaper()
    try:
        yield
    finally:
        # The child creates a separate session. An output-limit abort
        # can stop its launcher first. Reap any abandoned descendants.
        try:
            require(benchmark.overhead.cleanup_orphans(), "failed to clean up timer children")
        finally:
            require(libc.prctl(36, previous, 0, 0, 0) == 0, "failed to restore child subreaper")


def timer_fields(seconds):
    require(type(seconds) is int and seconds in (5, 60), "unsupported timer duration")
    if seconds == 60:
        return dict(timer=LONG_BINARY, timer_source=LONG_SOURCE, wall_timeout_ms=60000)
    return dict(timer=TIMER_BINARY, timer_source=TIMER_SOURCE)


def build_timer(root, *, seconds=5):
    fields = timer_fields(seconds)
    exe = root / "timer"
    source = TIMER.read_bytes()
    require(benchmark.sha(source) == TIMER_SOURCE, "different launcher source")
    path = TIMER
    if seconds == 60:
        # Leave the original launcher reproducible. Only extend the parent's
        # wall wait, keeping the same six CPU seconds in the child.
        source = source.replace(b"timeout < 10 || timeout > 5000", b"timeout != 60000")
        source = source.replace(b"(timeout + 999) / 1000 + 1", b"6")
        require(benchmark.sha(source) == LONG_SOURCE, "different long timer source")
        path = root / "overhead_timer.c"
        with path.open("xb") as stream:
            stream.write(source)
    subprocess.run([*TIMER_COMMAND, path, "-o", exe], check=True)
    require(benchmark.sha(exe.read_bytes()) == fields["timer"], "different launcher binary")
    return exe
