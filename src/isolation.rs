//! Opt-in kernel namespace execution. Counters remain application-mutable.
use crate::{output, runner, work_budget};
use durante::collect::{ACTIVITY_V2_COUNT, REP_LOCALITY_COUNT};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::ffi::{CString, OsString};
use std::fs::{self, DirBuilder, File, OpenOptions};
use std::io::{self, Read, Seek, Write};
use std::os::fd::{AsRawFd, FromRawFd, RawFd};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const SOURCE_SHA: &str = "9760d007363e3abba7c747489910f9f82d9fca53ba3bd3282e396fa3c97a3314";
const PATCH_SHA: &str = "617e143716b533c36535fea64be9192bc46b3c2d52d140c3dbbded90487b1b54";
const SDK_REPLAY_PATCH_SHA: &str =
    "f4a67909125264d21545b0c47bd0bd02c393b54e2e0b46b104630ad65b25918b";
const SOURCE_URL: &str =
    "https://github.com/containers/bubblewrap/releases/download/v0.12.0/bubblewrap-0.12.0.tar.xz";
const MAX_FILES: usize = 256;
const MAX_BYTES: u64 = 64 << 20;
const MAX_REPORT: u64 = 16 << 20;
const PROFILE: &str = "bubblewrap-0.12-durante-pid1-v1";

pub struct Options {
    pub drrun: PathBuf,
    pub client: PathBuf,
    pub report: PathBuf,
    pub workspace: PathBuf,
    pub launcher: PathBuf,
    pub timeout_ms: u64,
    pub output_dir: Option<PathBuf>,
    pub output_limit_bytes: u64,
    pub disallowed_cpu_features: Vec<String>,
    pub cpuid_profile: Option<String>,
    pub latency_bound: bool,
    /// Request the versioned static memory operand byte counter alongside the latency bound.
    pub memory_operand_bytes: bool,
    pub work_budget: Option<u64>,
    pub command: Vec<OsString>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    schema: u64,
    inputs: BuildInputs,
    binary_sha256: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct BuildInputs {
    version: String,
    source_url: String,
    source_sha256: String,
    patch_sha256: String,
    recipe: u64,
    meson_options: Vec<String>,
}

fn problem(message: &'static str) -> io::Error {
    io::Error::other(message)
}

fn verify_stdio_fd(fd: RawFd) -> io::Result<()> {
    let mut info = std::mem::MaybeUninit::<libc::stat>::uninit();
    let mut filesystem = std::mem::MaybeUninit::<libc::statfs>::uninit();
    // SAFETY: valid output buffers; these operations do not take ownership.
    if unsafe { libc::fstat(fd, info.as_mut_ptr()) } < 0
        || unsafe { libc::fstatfs(fd, filesystem.as_mut_ptr()) } < 0
    {
        return Err(problem(
            "isolation requires pipes or safe null-style stdio devices",
        ));
    }
    let info = unsafe { info.assume_init() };
    let filesystem = unsafe { filesystem.assume_init() };
    if !stdio_kind_permitted(info.st_mode, info.st_rdev, filesystem.f_type) {
        return Err(problem(
            "stdio must use anonymous pipes or null-style devices, not host file capabilities",
        ));
    }
    Ok(())
}

fn stdio_kind_permitted(mode: libc::mode_t, device: libc::dev_t, filesystem: libc::c_long) -> bool {
    if [
        0x9fa0,
        0x6265_6572,
        0x6367_7270,
        0x0027_e0eb,
        0x0904_1934,
        0x5049_4446,
        0x7363_6673,
        0x6462_6720,
        0x7472_6163,
        0x6265_6570,
    ]
    .contains(&filesystem)
    {
        return false;
    }
    let kind = mode & libc::S_IFMT;
    // An inherited regular file can be reopened through /proc/self/fd with
    // broader access than the original read-only FD. Keep host filesystem
    // capabilities out of the guest entirely, including named filesystem FIFOs.
    if kind == libc::S_IFIFO {
        return filesystem == 0x5049_5045; // PIPEFS_MAGIC: anonymous pipes only.
    }
    kind == libc::S_IFCHR
        && [
            libc::makedev(1, 3),
            libc::makedev(1, 5),
            libc::makedev(1, 8),
            libc::makedev(1, 9),
        ]
        .contains(&device)
}

fn safe_file(path: &Path, maximum: u64, executable: bool) -> io::Result<File> {
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NONBLOCK)
        .open(path)?;
    let info = file.metadata()?;
    if !info.is_file()
        || info.nlink() != 1
        || info.len() > maximum
        || info.mode() & 0o6022 != 0
        || (executable && info.mode() & 0o111 == 0)
    {
        return Err(problem("unsafe or oversized installation file"));
    }
    Ok(file)
}

fn read_bounded(path: &Path, maximum: u64) -> io::Result<Vec<u8>> {
    let file = safe_file(path, maximum, false)?;
    let before = file.metadata()?;
    let mut data = Vec::new();
    (&file).take(maximum + 1).read_to_end(&mut data)?;
    let after = file.metadata()?;
    if data.len() as u64 != before.len() || !unchanged(&before, &after) {
        return Err(problem("installation file changed while reading"));
    }
    Ok(data)
}

fn unchanged(a: &fs::Metadata, b: &fs::Metadata) -> bool {
    a.dev() == b.dev()
        && a.ino() == b.ino()
        && a.len() == b.len()
        && a.mtime() == b.mtime()
        && a.mtime_nsec() == b.mtime_nsec()
        && a.ctime() == b.ctime()
        && a.ctime_nsec() == b.ctime_nsec()
        && b.nlink() == 1
}

pub(crate) fn verify_launcher(path: &Path) -> io::Result<PathBuf> {
    let marker = path.with_file_name(format!(
        "{}.durante-isolation.json",
        path.file_name()
            .and_then(|name| name.to_str())
            .ok_or_else(|| problem("invalid launcher filename"))?
    ));
    let manifest: Manifest = serde_json::from_slice(&read_bounded(&marker, 65536)?)
        .map_err(|_| problem("invalid isolation manifest"))?;
    let expected = [
        "--buildtype=release",
        "-Dtests=false",
        "-Dman=disabled",
        "-Dselinux=disabled",
        "-Dbash_completion=disabled",
        "-Dzsh_completion=disabled",
    ];
    if manifest.schema != 1
        || manifest.inputs.version != "0.12.0"
        || manifest.inputs.source_url != SOURCE_URL
        || manifest.inputs.source_sha256 != SOURCE_SHA
        || manifest.inputs.patch_sha256 != PATCH_SHA
        || manifest.inputs.recipe != 1
        || manifest.inputs.meson_options != expected
    {
        return Err(problem(
            "isolation manifest does not match the reviewed profile",
        ));
    }
    let mut file = safe_file(path, 16 << 20, true)?;
    let before = file.metadata()?;
    let mut hash = Sha256::new();
    io::copy(&mut file, &mut hash)?;
    if !unchanged(&before, &file.metadata()?)
        || format!("{:x}", hash.finalize()) != manifest.binary_sha256
    {
        return Err(problem("isolation launcher hash mismatch"));
    }
    fs::canonicalize(path)
}

fn directory(path: &Path) -> io::Result<File> {
    OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)
}

pub(crate) fn verify_sdk(root: &Path) -> io::Result<()> {
    // Mount only the prepared public SDK package, never a broad installation
    // prefix such as a home directory or the host filesystem root.
    let allowed = [
        ".durante-runtime.json",
        ".durante-runtime.lock",
        "License.txt",
        "README",
        "bin64",
        "cmake",
        "ext",
        "include",
        "lib32",
        "lib64",
        "samples",
        "tools",
    ];
    let mut count = 0;
    for entry in fs::read_dir(root)? {
        count += 1;
        let name = entry?.file_name();
        if count > allowed.len() || !allowed.iter().any(|known| name == *known) {
            return Err(problem("SDK directory contains unrelated host files"));
        }
    }
    let manifest: Value =
        serde_json::from_slice(&read_bounded(&root.join(".durante-runtime.json"), 65536)?)
            .map_err(|_| problem("invalid SDK provenance"))?;
    if manifest["schema"] != 1
        || manifest["inputs"]["source_commit"] != "6847bb210bea0ca11d1bf47704383d6a075da490"
        || manifest["inputs"]["source_sha256"]
            != "e2b7d3f1917ff64e644b81efd96a610a3c622f4857c75593fef5d5e581c231f6"
        || manifest["inputs"]["patch_sha256"]
            != "bc899631e407d25e36bccdee29cf9a8451f479ea925a0f5d3d59781f9cf0e159"
        || manifest["inputs"]["code_replay_patch_sha256"] != SDK_REPLAY_PATCH_SHA
        || manifest["inputs"]["recipe"] != 1
    {
        return Err(problem(
            "SDK source inputs differ from the reviewed runtime",
        ));
    }
    let bytes = read_bounded(&root.join("lib64/release/libdynamorio.so"), 64 << 20)?;
    let expected = format!("{:x}", Sha256::digest(&bytes));
    if manifest["artifacts"]["lib64/release/libdynamorio.so"] != expected {
        return Err(problem("SDK release runtime differs from its manifest"));
    }
    Ok(())
}

fn child_open(parent: RawFd, name: &std::ffi::OsStr) -> io::Result<File> {
    let name = CString::new(name.as_bytes())?;
    // SAFETY: parent remains open and name is one readdir-provided leaf.
    let fd = unsafe {
        libc::openat(
            parent,
            name.as_ptr(),
            libc::O_RDONLY | libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC,
        )
    };
    if fd < 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(unsafe { File::from_raw_fd(fd) })
}

fn snapshot_open(parent: RawFd, name: &std::ffi::OsStr) -> io::Result<File> {
    let name = CString::new(name.as_bytes())?;
    // O_PATH inspects a node without opening a device or waiting on a FIFO.
    // SAFETY: name is one readdir leaf and parent remains live through openat.
    let fd = unsafe {
        libc::openat(
            parent,
            name.as_ptr(),
            libc::O_PATH | libc::O_NOFOLLOW | libc::O_CLOEXEC,
        )
    };
    if fd < 0 {
        return Err(io::Error::last_os_error());
    }
    let pinned = unsafe { File::from_raw_fd(fd) };
    let before = pinned.metadata()?;
    if !(before.is_dir() || before.is_file() && before.nlink() == 1) {
        return Err(problem(
            "workspace node must be a directory or single-link regular file",
        ));
    }
    // Only reopen the kernel-owned alias of this pinned inode. A pathname race
    // cannot substitute a symlink or device between validation and read-open.
    let mut options = OpenOptions::new();
    options.read(true).custom_flags(
        libc::O_CLOEXEC
            | libc::O_NONBLOCK
            | if before.is_dir() {
                libc::O_DIRECTORY
            } else {
                0
            },
    );
    let readable = options.open(format!("/proc/self/fd/{fd}"))?;
    let after = readable.metadata()?;
    if before.dev() != after.dev()
        || before.ino() != after.ino()
        || before.file_type() != after.file_type()
        || (before.is_file() && !unchanged(&before, &after))
    {
        return Err(problem("workspace node changed before reading"));
    }
    Ok(readable)
}

fn children(file: &File) -> io::Result<fs::ReadDir> {
    fs::read_dir(format!("/proc/self/fd/{}", file.as_raw_fd()))
}

#[derive(Default)]
struct CopyBudget {
    entries: usize,
    bytes: u64,
}

fn copy_workspace(
    source: &File,
    destination: &Path,
    depth: usize,
    budget: &mut CopyBudget,
) -> io::Result<()> {
    if depth > 8 {
        return Err(problem("workspace nesting exceeds eight directories"));
    }
    for entry in children(source)? {
        let name = entry?.file_name();
        budget.entries += 1;
        if budget.entries > MAX_FILES {
            return Err(problem("workspace entry limit exceeded"));
        }
        let mut input = snapshot_open(source.as_raw_fd(), &name)?;
        let before = input.metadata()?;
        let target = destination.join(&name);
        if before.is_dir() {
            DirBuilder::new().mode(0o700).create(&target)?;
            copy_workspace(&input, &target, depth + 1, budget)?;
        } else if before.is_file() && before.nlink() == 1 {
            budget.bytes = budget
                .bytes
                .checked_add(before.len())
                .ok_or_else(|| problem("workspace byte limit exceeded"))?;
            if budget.bytes > MAX_BYTES {
                return Err(problem("workspace byte limit exceeded"));
            }
            let mut output = OpenOptions::new()
                .write(true)
                .create_new(true)
                .mode(0o600)
                .open(&target)?;
            let copied = io::copy(&mut (&mut input).take(before.len() + 1), &mut output)?;
            if copied != before.len() || !unchanged(&before, &input.metadata()?) {
                return Err(problem("workspace file changed during snapshot"));
            }
            output.set_permissions(fs::Permissions::from_mode(if before.mode() & 0o111 != 0 {
                0o700
            } else {
                0o600
            }))?;
        } else {
            return Err(problem(
                "workspace permits only directories and single-link regular files",
            ));
        }
    }
    Ok(())
}

// A pre-existing, bounded cgroup namespace is an operator prerequisite. This
// code neither creates host cgroups nor trusts look-alike files on another FS.
pub(crate) fn resource_limits() -> io::Result<Value> {
    if fs::read("/proc/self/cgroup")? != b"0::/\n" {
        return Err(problem(
            "isolation requires a private bounded cgroup v2 namespace",
        ));
    }
    let root = directory(Path::new("/sys/fs/cgroup"))?;
    let mut st = std::mem::MaybeUninit::<libc::statfs>::uninit();
    // SAFETY: fstatfs initializes the provided structure on success.
    if unsafe { libc::fstatfs(root.as_raw_fd(), st.as_mut_ptr()) } != 0
        || unsafe { st.assume_init() }.f_type != 0x6367_7270
    {
        return Err(problem("resource control mount is not cgroup v2"));
    }
    let read = |name: &str| -> io::Result<String> {
        let file = child_open(root.as_raw_fd(), std::ffi::OsStr::new(name))?;
        let mut data = String::new();
        file.take(129).read_to_string(&mut data)?;
        if data.len() > 128 {
            return Err(problem("oversized cgroup limit"));
        }
        Ok(data)
    };
    parse_limits(&read("memory.max")?, &read("pids.max")?, &read("cpu.max")?)
}

fn parse_limits(memory: &str, pids: &str, cpu: &str) -> io::Result<Value> {
    let number = |value: &str| {
        value
            .trim()
            .parse::<u64>()
            .map_err(|_| problem("cgroup limits must be finite positive integers"))
    };
    let memory = number(memory)?;
    let pids = number(pids)?;
    let fields: Vec<_> = cpu.split_whitespace().collect();
    if fields.len() != 2 {
        return Err(problem("invalid cgroup CPU quota"));
    }
    let quota = number(fields[0])?;
    let period = number(fields[1])?;
    if memory == 0
        || memory > 4 << 30
        || pids == 0
        || pids > 256
        || quota == 0
        || period == 0
        || quota as u128 > period as u128 * 8
    {
        return Err(problem("cgroup limits exceed the isolation profile"));
    }
    Ok(json!({"memory_max_bytes":memory,"pids_max":pids,
        "cpu_quota_us":quota,"cpu_period_us":period}))
}

fn policy(path: &Path) -> io::Result<File> {
    // classic BPF: enforce AMD64, reject x32, then deny selected host-control
    // interfaces. Namespace/capability restrictions are independently required.
    let statement = |code, k| libc::sock_filter {
        code,
        jt: 0,
        jf: 0,
        k,
    };
    let jump = |code, k, jt, jf| libc::sock_filter { code, jt, jf, k };
    let mut rules = vec![
        statement(0x20, 4),
        jump(0x15, 0xc000_003e, 1, 0),
        statement(0x06, 0x8000_0000),
        statement(0x20, 0),
        jump(0x45, 0x4000_0000, 0, 1),
        statement(0x06, 0x8000_0000),
    ];
    // Rust's exec-error/pidfd handshake uses connected AF_UNIX stream/seqpacket
    // pairs. Datagram pairs can send to a named socket and are not permitted.
    // Reconnection/binding is independently denied below.
    rules.extend([
        jump(0x15, libc::SYS_socketpair as u32, 0, 8),
        statement(0x20, 16), // seccomp_data.args[0], native little-endian ABI.
        jump(0x15, libc::AF_UNIX as u32, 0, 5),
        statement(0x20, 24), // args[1]: mask SOCK_CLOEXEC/SOCK_NONBLOCK flags.
        statement(0x54, 0xf),
        jump(0x15, libc::SOCK_STREAM as u32, 1, 0),
        jump(0x15, libc::SOCK_SEQPACKET as u32, 0, 1),
        statement(0x06, 0x7fff_0000),
        statement(0x06, 0x0005_0000 | libc::EPERM as u32),
    ]);
    // CPython changes descriptor flags; Java queries queued bytes with FIONREAD.
    // Node/libuv uses generic FIONBIO to toggle the open file description's
    // O_NONBLOCK flag (also exposed through fcntl), not a driver-specific ioctl.
    // These operations do not mutate the backing inode.
    // All other ioctls (including reflink/filesystem mutation) remain denied.
    rules.extend([
        jump(0x15, libc::SYS_ioctl as u32, 0, 7),
        statement(0x20, 24),
        jump(0x15, libc::FIOCLEX as u32, 3, 0),
        jump(0x15, libc::FIONCLEX as u32, 2, 0),
        jump(0x15, libc::FIONREAD as u32, 1, 0),
        jump(0x15, libc::FIONBIO as u32, 0, 1),
        statement(0x06, 0x7fff_0000),
        statement(0x06, 0x0005_0000 | libc::EPERM as u32),
    ]);
    let denied = [
        libc::SYS_ptrace,
        libc::SYS_process_vm_readv,
        libc::SYS_process_vm_writev,
        libc::SYS_pidfd_getfd,
        libc::SYS_mount,
        libc::SYS_umount2,
        libc::SYS_pivot_root,
        libc::SYS_setns,
        libc::SYS_unshare,
        libc::SYS_bpf,
        libc::SYS_perf_event_open,
        libc::SYS_userfaultfd,
        libc::SYS_fallocate,
        libc::SYS_io_uring_setup,
        libc::SYS_io_uring_register,
        libc::SYS_io_uring_enter,
        libc::SYS_io_setup,
        libc::SYS_io_submit,
        libc::SYS_io_cancel,
        libc::SYS_io_getevents,
        333, // io_pgetevents on AMD64 (not exposed by this libc crate).
        libc::SYS_socket,
        libc::SYS_connect,
        libc::SYS_bind,
        libc::SYS_listen,
        libc::SYS_accept,
        libc::SYS_accept4,
        libc::SYS_keyctl,
        libc::SYS_add_key,
        libc::SYS_request_key,
        libc::SYS_setxattr,
        libc::SYS_lsetxattr,
        libc::SYS_fsetxattr,
        libc::SYS_chmod,
        libc::SYS_fchmod,
        libc::SYS_fchmodat,
        libc::SYS_fchmodat2,
        libc::SYS_chown,
        libc::SYS_fchown,
        libc::SYS_lchown,
        libc::SYS_fchownat,
    ];
    for syscall in denied {
        rules.push(jump(0x15, syscall as u32, 0, 1));
        rules.push(statement(0x06, 0x0005_0000 | libc::EPERM as u32));
    }
    rules.push(statement(0x06, 0x7fff_0000));
    let mut output = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(path)?;
    for rule in rules {
        output.write_all(&rule.code.to_ne_bytes())?;
        output.write_all(&[rule.jt, rule.jf])?;
        output.write_all(&rule.k.to_ne_bytes())?;
    }
    drop(output);
    File::open(path)
}

fn failure_execution(inner: &Value) -> Option<Value> {
    let execution = inner.get("execution")?;
    let state = execution.get("state")?.as_str()?;
    if !matches!(
        state,
        "launch_failed"
            | "complete"
            | "incomplete"
            | "cancelled"
            | "timed_out"
            | "work_budget_exceeded"
            | "wait_failed"
            | "cleanup_failed"
    ) {
        return None;
    }
    // Preserve only termination diagnostics, never counters or an accepted report.
    // In particular, an exit code of 128 + N is not evidence of signal N.
    let mut diagnostic = json!({"state": state});
    for (name, minimum, maximum) in [
        ("root_pid", 1, i32::MAX as u64),
        ("exit_code", 0, 255),
        ("signal", 1, 64),
    ] {
        let value = execution.get(name)?;
        if !value.is_null()
            && !value
                .as_u64()
                .is_some_and(|number| (minimum..=maximum).contains(&number))
        {
            return None;
        }
        diagnostic[name] = value.clone();
    }
    if !diagnostic["exit_code"].is_null() && !diagnostic["signal"].is_null() {
        return None;
    }
    Some(diagnostic)
}

fn inner_envelope(value: &Value, state: &str) -> bool {
    value["schema"] == 1
        && value["authority"] == "diagnostic_only"
        && value["integrity_verified"] == false
        && value["measurement_contract"] == durante::report::measurement_contract()
        && value["security"]["counter_integrity"] == "application_mutable"
        && value["execution"]["state"] == state
        && value["execution"]["cleanup_complete"] == true
        && value["execution"]["records_cleanup_complete"] == true
}

fn valid_budget_stop(inner: &Value, limit: u64) -> bool {
    let Some(execution) = failure_execution(inner) else {
        return false;
    };
    if !inner_envelope(inner, "work_budget_exceeded")
        || !execution["root_pid"].is_u64()
        || !inner["execution"]["cancel_signal"].is_null()
        || (execution["exit_code"].is_null() && execution["signal"] != libc::SIGKILL)
    {
        return false;
    }
    let Some(progress) = work_budget::validate_receipt(&inner["work_budget"], limit, true) else {
        return false;
    };
    let measurement = &inner["measurement"];
    if inner["work_budget"]["observation"] == "terminal" {
        valid_completed_measurement(inner, "work_budget_exceeded")
            && progress.matches_terminal(measurement)
    } else {
        inner["execution"]["work_budget_killed_processes"]
            .as_u64()
            .is_some_and(|n| {
                n > 0
                    && inner["execution"]["supervisor_reaped_processes"]
                        .as_u64()
                        .is_some_and(|total| n <= total)
            })
            && inner["execution"].get("independent_child_signal").is_none()
            && measurement["valid"] == false
            && measurement["complete"] == false
            && measurement.get("instructions").is_none()
            && measurement.get("locality").is_none()
            && measurement.get("activity").is_none()
            && measurement.get("rep_locality").is_none()
    }
}

fn valid_inner(value: &Value) -> bool {
    valid_completed_measurement(value, "complete")
}

fn valid_completed_measurement(value: &Value, state: &str) -> bool {
    let base = inner_envelope(value, state)
        && value["measurement"]["valid"] == true
        && value["measurement"]["complete"] == true
        && value["measurement"]["authority"] == "diagnostic_only"
        && value["measurement"]["integrity_verified"] == false
        && value["measurement"]["measurement_contract"] == durante::report::measurement_contract()
        && value["measurement"]["instructions"]
            .as_u64()
            .is_some_and(|n| n > 0);
    if !base {
        return false;
    }
    let measurement = &value["measurement"];
    if measurement["schema"] != 1
        || measurement["metric"] != "bb_entry_app_instructions"
        || measurement["scope"] != "process_tree_user_code"
        || measurement.get("reason").is_some()
    {
        return false;
    }
    let Some(processes) = measurement["processes"].as_array() else {
        return false;
    };
    let Some(segments) = measurement["segments"].as_array() else {
        return false;
    };
    if processes.is_empty()
        || processes.len() > MAX_FILES
        || segments.is_empty()
        || segments.len() > durante::collect::MAX_EVENTS * MAX_FILES
        || measurement["process_count"].as_u64() != Some(processes.len() as u64)
        || measurement["image_count"].as_u64() != Some(segments.len() as u64)
    {
        return false;
    }
    let latency = measurement.get("latency_bound").is_some();
    let operand_bytes = measurement.get("memory_operand_bytes").is_some();
    if operand_bytes && (!latency || measurement["signals_observed"].as_u64() != Some(0)) {
        return false;
    }
    let locality = measurement.get("locality").is_some();
    let activity = measurement.get("activity");
    let rep_locality = measurement.get("rep_locality").is_some();
    let Some(rep) = measurement["rep_bytes_enabled"].as_bool() else {
        return false;
    };
    let detailed = measurement.get("rep_breakdown").is_some();
    let protected = measurement.get("meter_protection").is_some()
        || value.get("meter_protection").is_some()
        || value.get("meter_protection_requested").is_some();
    if (locality && (latency || protected))
        || (activity.is_some() && !locality)
        || (rep_locality && (activity.is_none() || !rep || !detailed))
    {
        return false;
    }
    const COUNTER_COUNT: usize = 7 + 4 + ACTIVITY_V2_COUNT + REP_LOCALITY_COUNT;
    let read_counters = |row: &Value| {
        // Keep legacy reports absent at every level. The zeroes are only
        // internal accumulators for the existing checked-sum validation.
        let [serial_pairs, serial_far, parallel_pairs, parallel_far] = match row.get("locality") {
            None if !locality => [0; 4],
            Some(sample) if locality && sample.as_object()?.len() == 5 => {
                if sample["version"].as_u64()? != 1 {
                    return None;
                }
                [
                    sample["serial_pairs"].as_u64()?,
                    sample["serial_far"].as_u64()?,
                    sample["parallel_pairs"].as_u64()?,
                    sample["parallel_far"].as_u64()?,
                ]
            }
            _ => return None,
        };
        if serial_far > serial_pairs || parallel_far > parallel_pairs {
            return None;
        }
        let activity = match (row.get("activity"), activity) {
            (None, None) => [0; ACTIVITY_V2_COUNT],
            (Some(sample), Some(tree)) => durante::collect::activity_counts_from_report(
                sample,
                tree["version"].as_u64()?,
                serial_far,
            )?,
            _ => return None,
        };
        let rep_locality = match row.get("rep_locality") {
            None if !rep_locality => [0; REP_LOCALITY_COUNT],
            Some(_) if rep_locality => durante::collect::rep_locality_from_report(row)?,
            _ => return None,
        };
        let base = [
            row["instructions"].as_u64()?,
            row["rep_bytes"].as_u64()?,
            row["rep_entries"].as_u64()?,
            row["unsupported_rep_entries"].as_u64()?,
            row["signals_observed"].as_u64()?,
            runner::counter_value(row, "latency_bound", "cycles_x16", latency)?,
            runner::counter_value(row, "memory_operand_bytes", "bytes", operand_bytes)?,
            serial_pairs,
            serial_far,
            parallel_pairs,
            parallel_far,
        ];
        let mut counters = [0; COUNTER_COUNT];
        counters[..base.len()].copy_from_slice(&base);
        let (activity_out, rep_out) = counters[base.len()..].split_at_mut(ACTIVITY_V2_COUNT);
        activity_out.copy_from_slice(&activity);
        rep_out.copy_from_slice(&rep_locality);
        Some(counters)
    };
    let read_breakdown = |row: &Value| {
        if !detailed {
            // A zero local accumulator is not an asserted legacy breakdown.
            // Every level must omit the field, and the original report is kept.
            return row
                .get("rep_breakdown")
                .is_none()
                .then(durante::report::RepBreakdown::default);
        }
        let breakdown = durante::report::RepBreakdown::from_value(row.get("rep_breakdown")?)?;
        breakdown
            .matches_totals(
                row["rep_bytes"].as_u64()?,
                row["rep_entries"].as_u64()?,
                rep,
            )
            .then_some(breakdown)
    };
    let Some(expected_breakdown) = read_breakdown(measurement) else {
        return false;
    };
    let mut ids = BTreeSet::new();
    let mut sums = BTreeMap::new();
    for process in processes {
        let Some(pid) = process["pid"]
            .as_u64()
            .filter(|pid| *pid > 0 && *pid <= i32::MAX as u64)
        else {
            return false;
        };
        if !ids.insert(pid) || process["exit_code"].as_u64().is_none_or(|code| code > 255) {
            return false;
        }
        sums.insert(
            pid,
            (
                [0_u64; COUNTER_COUNT],
                0_u64,
                durante::report::RepBreakdown::default(),
            ),
        );
    }
    if !measurement["root_pid"]
        .as_u64()
        .is_some_and(|pid| ids.contains(&pid))
    {
        return false;
    }
    let mut totals = [0_u64; COUNTER_COUNT];
    let mut breakdown_totals = durante::report::RepBreakdown::default();
    for segment in segments {
        let Some(pid) = segment["pid"].as_u64() else {
            return false;
        };
        let Some((sums, count, process_breakdown)) = sums.get_mut(&pid) else {
            return false;
        };
        *count += 1;
        let Some(counters) = read_counters(segment) else {
            return false;
        };
        for (index, value) in counters.into_iter().enumerate() {
            let Some(sum) = sums[index].checked_add(value) else {
                return false;
            };
            sums[index] = sum;
            let Some(sum) = totals[index].checked_add(value) else {
                return false;
            };
            totals[index] = sum;
        }
        let Some(breakdown) = read_breakdown(segment) else {
            return false;
        };
        let Some(sum) = process_breakdown.checked_add(breakdown) else {
            return false;
        };
        *process_breakdown = sum;
        let Some(sum) = breakdown_totals.checked_add(breakdown) else {
            return false;
        };
        breakdown_totals = sum;
    }
    for process in processes {
        let (sums, count, breakdown) = &sums[&process["pid"].as_u64().unwrap()];
        if process["images"].as_u64() != Some(*count) {
            return false;
        }
        if read_counters(process) != Some(*sums) {
            return false;
        }
        if read_breakdown(process) != Some(*breakdown) {
            return false;
        }
    }
    if (!rep && (totals[1] != 0 || totals[2] != 0 || totals[3] != 0))
        || (totals[2] == 0 && totals[1] != 0)
    {
        return false;
    }
    if measurement["rep_telemetry_status"] != durante::report::rep_telemetry_status(rep, totals[3])
        || measurement["quality"]
            != if totals[4] == 0 {
                "uninterrupted"
            } else {
                "signals_observed"
            }
    {
        return false;
    }
    expected_breakdown == breakdown_totals && read_counters(measurement) == Some(totals)
}

fn cleanup_tree_bounded(root: &Path, depth: usize, entries: &mut usize) -> io::Result<()> {
    if depth > 9 {
        return Err(problem("unexpected cleanup depth"));
    }
    let held = directory(root)?;
    for entry in children(&held)? {
        let entry = entry?;
        *entries += 1;
        if *entries > MAX_FILES + 4 {
            return Err(problem("unexpected cleanup contents"));
        }
        let name = entry.file_name();
        let path = root.join(&name);
        if entry.file_type()?.is_dir() {
            cleanup_tree_bounded(&path, depth + 1, entries)?;
        } else {
            let name = CString::new(name.as_bytes())?;
            // SAFETY: unlink one leaf through the held original directory FD.
            if unsafe { libc::unlinkat(held.as_raw_fd(), name.as_ptr(), 0) } < 0 {
                return Err(io::Error::last_os_error());
            }
        }
    }
    fs::remove_dir(root)
}

pub fn run(options: Options) -> Result<i32, String> {
    if options.command.is_empty()
        || !(1..=86_400_000).contains(&options.timeout_ms)
        || !(1..=output::MAX_LIMIT).contains(&options.output_limit_bytes)
    {
        return Err("target command and bounded timeout required".into());
    }
    for fd in 0..=if options.output_dir.is_some() { 0 } else { 2 } {
        verify_stdio_fd(fd)
            .map_err(|_| "isolation requires ordinary safe stdin/stdout/stderr handles")?;
    }
    let launcher = verify_launcher(&options.launcher)
        .map_err(|_| "verified patched isolation launcher required")?;
    let drrun = runner::trusted_installation(&options.drrun, true)
        .map_err(|_| "trusted SDK launcher required")?;
    if drrun.file_name() != Some(std::ffi::OsStr::new("drrun"))
        || drrun.parent().and_then(Path::file_name) != Some(std::ffi::OsStr::new("bin64"))
    {
        return Err("isolation requires the SDK bin64/drrun layout".into());
    }
    let sdk = drrun
        .parent()
        .and_then(Path::parent)
        .ok_or("invalid SDK layout")?;
    verify_sdk(sdk).map_err(|_| "prepared public SDK with matching provenance required")?;
    let client = runner::trusted_installation(&options.client, false)
        .map_err(|_| "trusted client required")?;
    let current = runner::trusted_installation(
        &std::env::current_exe().map_err(|_| "cannot locate CLI")?,
        true,
    )
    .map_err(|_| "trusted CLI required")?;
    let resources = resource_limits().map_err(|_| {
        "a finite cgroup v2 namespace is required (memory<=4GiB, pids<=256, CPU<=8 cores)"
    })?;
    runner::protect_supervisor().map_err(|_| "cannot protect supervisor")?;
    let mut report = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(&options.report)
        .map_err(|_| "final report must be a fresh private file")?;
    let scratch =
        runner::Records::create(None, true).map_err(|_| "cannot create private isolation state")?;
    let work = scratch.path.join("work");
    let capture = scratch.path.join("inner.json");
    let policy_path = scratch.path.join("policy.bpf");
    let started = Instant::now();
    let mut result = json!({"schema":1,"authority":"diagnostic_only","integrity_verified":false, "security":{
        "counter_integrity":"application_mutable","isolation":PROFILE,
        "external_resource_limits_required":true,"cgroup_limits":resources},
        "measurement_contract":durante::report::measurement_contract(),
        "execution":{"state":"launch_failed","wrapper_exit_code":null,
        "cleanup_complete":true,"scratch_cleanup_complete":true,"wall_time_ms":0}});
    if !options.disallowed_cpu_features.is_empty() {
        result["disallowed_cpu_features"] = json!(options.disallowed_cpu_features);
    }
    if let Some(profile) = &options.cpuid_profile {
        result["cpuid_profile"] = json!(profile);
    }
    if options.latency_bound {
        result["latency_bound_version"] = json!(1);
    }
    if options.memory_operand_bytes {
        result["memory_operand_bytes_version"] = json!(1);
    }
    if let Some(limit) = options.work_budget {
        result["work_budget"] = work_budget::unavailable(limit);
    }
    result["output"] = match &options.output_dir {
        Some(path) => json!({"mode":"capture_requested", "directory":path,
            "limit_bytes":options.output_limit_bytes, "published":false, "complete":false}),
        None => json!({"mode":"inherited", "external_quota_required":true}),
    };
    let outcome = execute(
        &options,
        &launcher,
        &drrun,
        sdk,
        &client,
        &current,
        &scratch.path,
        &work,
        &capture,
        &policy_path,
        &mut result,
    );
    let mut code = match outcome {
        Ok(code) => code,
        Err(message) => {
            result["execution"]["reason"] = json!(message);
            if result["execution"]["state"] == "complete" {
                result["execution"]["state"] = json!("incomplete");
            }
            1
        }
    };
    result["execution"]["wall_time_ms"] = json!(started.elapsed().as_millis() as u64);
    if result["execution"]["cleanup_complete"] != true
        || cleanup_tree_bounded(&scratch.path, 0, &mut 0).is_err()
    {
        result["execution"]["scratch_cleanup_complete"] = json!(false);
        result["execution"]["state"] = json!("cleanup_failed");
        result["execution"]["retained_scratch"] = json!(scratch.path);
        if let Some(limit) = options.work_budget {
            result["work_budget"] = work_budget::unavailable(limit);
        }
        result
            .as_object_mut()
            .unwrap()
            .remove("untrusted_inner_report");
        code = 1;
    }
    runner::verify_report_path(&report, &options.report, 0)
        .map_err(|_| "final report was modified")?;
    serde_json::to_writer_pretty(&mut report, &result).map_err(|_| "cannot write final report")?;
    writeln!(report)
        .and_then(|()| report.sync_data())
        .map_err(|_| "cannot finish final report")?;
    let length = report
        .stream_position()
        .map_err(|_| "cannot verify final report")?;
    runner::verify_report_path(&report, &options.report, length)
        .map_err(|_| "final report changed")?;
    Ok(code)
}

#[allow(clippy::too_many_arguments)]
fn execute(
    options: &Options,
    launcher: &Path,
    drrun: &Path,
    sdk: &Path,
    client: &Path,
    current: &Path,
    scratch: &Path,
    work: &Path,
    capture: &Path,
    policy_path: &Path,
    result: &mut Value,
) -> Result<i32, &'static str> {
    DirBuilder::new()
        .mode(0o700)
        .create(work)
        .map_err(|_| "cannot create workspace snapshot")?;
    let source = directory(&options.workspace).map_err(|_| "workspace must be a real directory")?;
    copy_workspace(&source, work, 0, &mut CopyBudget::default())
        .map_err(|_| "workspace snapshot rejected unsafe, changing or oversized input")?;
    OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(capture)
        .map_err(|_| "cannot create private capture file")?;
    let filter = policy(policy_path).map_err(|_| "cannot prepare isolation policy")?;
    let _owner = runner::ProcessOwner::new().map_err(|_| "cannot own isolation process tree")?;
    let mut command = Command::new(launcher);
    command.env_clear().args([
        "--unshare-user",
        "--unshare-pid",
        "--unshare-net",
        "--unshare-ipc",
        "--unshare-uts",
        "--disable-userns",
        "--assert-userns-disabled",
        "--cap-drop",
        "ALL",
        "--new-session",
        "--die-with-parent",
        "--hostname",
        "durante",
        "--clearenv",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
        "--setenv",
        "LANG",
        "C",
        "--setenv",
        "LC_ALL",
        "C",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "TMPDIR",
        "/tmp",
        "--setenv",
        "MALLOC_ARENA_MAX",
        "2",
        "--setenv",
        "DYNAMORIO_CONFIGDIR",
        "/tmp",
    ]);
    for system in ["/usr/bin", "/usr/lib", "/usr/lib64"] {
        if Path::new(system).is_dir() {
            command.args(["--ro-bind", system, system]);
        }
    }
    command.args([
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--size",
        "134217728",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/capture",
    ]);
    for system in ["/etc/ld.so.cache", "/etc/localtime"] {
        if let Ok(info) = fs::symlink_metadata(system) {
            if info.is_file() {
                command.args(["--ro-bind", system, system]);
            }
        }
    }
    command
        .arg("--ro-bind")
        .arg(sdk)
        .arg(sdk)
        .arg("--ro-bind")
        .arg(client)
        .arg(client)
        .arg("--ro-bind")
        .arg(current)
        .arg("/opt/durante/durante")
        .arg("--ro-bind")
        .arg(work)
        .arg("/work")
        .arg("--bind")
        .arg(capture)
        .arg("/capture/report.json")
        .args([
            "--remount-ro",
            "/proc",
            "--remount-ro",
            "/dev",
            "--remount-ro",
            "/",
            "--seccomp",
        ])
        .arg(filter.as_raw_fd().to_string())
        .args([
            "--chdir",
            "/work",
            "--",
            "/opt/durante/durante",
            "run",
            "--drrun",
        ])
        .arg(drrun)
        .arg("--client")
        .arg(client)
        .args([
            "--report",
            "/capture/report.json",
            "--report-existing",
            "--timeout-ms",
        ])
        .arg(options.timeout_ms.to_string());
    for feature in &options.disallowed_cpu_features {
        command.args(["--disallow-cpu-feature", feature]);
    }
    if let Some(profile) = &options.cpuid_profile {
        command.args(["--cpuid-profile", profile]);
    }
    if let Some(limit) = options.work_budget {
        command.arg("--work-budget").arg(limit.to_string());
    }
    if options.latency_bound {
        command.arg("--latency-bound");
    }
    if options.memory_operand_bytes {
        command.arg("--memory-operand-bytes");
    }
    command
        .arg("--")
        .args(&options.command)
        .stdin(Stdio::inherit())
        .stdout(Stdio::inherit())
        .stderr(Stdio::inherit())
        .process_group(0);
    let mut output = options
        .output_dir
        .as_ref()
        .map(|path| {
            let mut output = output::Capture::create(path, options.output_limit_bytes)
                .map_err(|_| "output directory must be fresh, private and writable")?;
            output
                .configure(&mut command)
                .map_err(|_| "cannot prepare bounded output pipes")?;
            result["output"] = output.summary();
            Ok::<_, &'static str>(output)
        })
        .transpose()?;
    let parent = std::process::id() as libc::pid_t;
    let policy_fd = filter.as_raw_fd();
    let cpu = options.timeout_ms.div_ceil(1000) + 1;
    // SAFETY: only async-signal-safe immediate libc operations are used here.
    unsafe {
        command.pre_exec(move || {
            let mut action: libc::sigaction = std::mem::zeroed();
            action.sa_sigaction = libc::SIG_DFL;
            libc::sigemptyset(&mut action.sa_mask);
            for signal in [libc::SIGINT, libc::SIGTERM, libc::SIGPIPE] {
                if libc::sigaction(signal, &action, std::ptr::null_mut()) < 0 {
                    return Err(io::Error::last_os_error());
                }
            }
            if libc::prctl(libc::PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) < 0
                || libc::syscall(libc::SYS_close_range, 3_u32, u32::MAX, 4_u32) < 0
                || libc::fcntl(policy_fd, libc::F_SETFD, 0) < 0
                || libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGKILL, 0, 0, 0) < 0
                || libc::getppid() != parent
            {
                return Err(io::Error::last_os_error());
            }
            for (kind, value) in [
                (libc::RLIMIT_CORE, 0),
                (libc::RLIMIT_FSIZE, MAX_REPORT),
                (libc::RLIMIT_AS, 1 << 30),
                (libc::RLIMIT_CPU, cpu),
                (libc::RLIMIT_NOFILE, 1024),
            ] {
                let limit = libc::rlimit {
                    rlim_cur: value,
                    rlim_max: value,
                };
                if libc::setrlimit(kind, &limit) < 0 {
                    return Err(io::Error::last_os_error());
                }
            }
            Ok(())
        });
    }
    if runner::cancellation_signal() != 0 {
        return Err("isolation cancelled before launch");
    }
    let child = command
        .spawn()
        .map_err(|_| "isolation launch failed; no unisolated fallback")?;
    // Command retains its configured pipe writers; close these parent copies
    // before monitoring EOF. Only the child should keep the write descriptors.
    drop(command);
    let pid = child.id();
    drop(child);
    result["execution"]["wrapper_pid"] = json!(pid);
    let deadline = Instant::now() + Duration::from_millis(options.timeout_ms);
    let mut waited = runner::WaitState::default();
    let mut watch = runner::RootWatch::new(pid);
    let (state, mut code, forced) = loop {
        let signal = runner::cancellation_signal();
        if signal != 0 {
            break ("cancelled", 128 + signal, true);
        }
        if Instant::now() >= deadline {
            break ("timed_out", 124, true);
        }
        if let Some(output) = &mut output {
            match output.drain_tick() {
                Ok(true) => break ("output_limit", 125, true),
                Ok(false) => {}
                Err(_) => break ("output_failed", 1, true),
            }
        }
        match runner::reap(pid, &mut waited) {
            Ok(false) if output.as_ref().is_none_or(output::Capture::eof) => {
                break ("complete", 0, false)
            }
            Ok(false) => {}
            Err(_) => break ("wait_failed", 1, true),
            Ok(true) => {}
        }
        watch.pause(&waited, runner::POLL_INTERVAL);
    };
    let cleaned = !forced || runner::cleanup_tree(pid, &mut waited);
    result["execution"]["state"] = json!(state);
    result["execution"]["cleanup_complete"] = json!(cleaned);
    result["execution"]["supervisor_reaped_processes"] = json!(waited.reaped);
    if let Some(status) = waited.root_status {
        if libc::WIFEXITED(status) {
            result["execution"]["wrapper_exit_code"] = json!(libc::WEXITSTATUS(status));
        } else if libc::WIFSIGNALED(status) {
            result["execution"]["wrapper_signal"] = json!(libc::WTERMSIG(status));
        }
    }
    if let Some(output) = &mut output {
        // A forced stop preserves a bounded prefix; it need not read everything
        // that was queued. Never let final draining delay process cleanup.
        if cleaned && forced {
            let _ = output.drain_tick();
        }
        output.close_pipes();
        if cleaned && output.publish().is_err() {
            result["output"] = output.summary();
            result["execution"]["state"] = json!("output_failed");
            return Ok(1);
        }
        result["output"] = output.summary();
    }
    let success = waited
        .root_status
        .is_some_and(|status| libc::WIFEXITED(status) && libc::WEXITSTATUS(status) == 0);
    if !cleaned {
        result["execution"]["state"] = json!("cleanup_failed");
        return Ok(1);
    }
    if forced {
        return Ok(code);
    }
    let requested_options_match = |inner: &Value| {
        runner::policy_matches(inner, &options.disallowed_cpu_features)
            && runner::cpuid_profile_matches(inner, options.cpuid_profile.as_deref())
            && inner.get("latency_bound_version") == options.latency_bound.then_some(&json!(1))
            && inner.get("memory_operand_bytes_version")
                == options.memory_operand_bytes.then_some(&json!(1))
    };
    let measurement_options_match = |measurement: &Value| {
        runner::policy_matches(measurement, &options.disallowed_cpu_features)
            && runner::cpuid_profile_matches(measurement, options.cpuid_profile.as_deref())
            && runner::counter_matches(
                measurement,
                "latency_bound",
                "cycles_x16",
                options.latency_bound,
            )
            && runner::counter_matches(
                measurement,
                "memory_operand_bytes",
                "bytes",
                options.memory_operand_bytes,
            )
    };
    if !success {
        result["execution"]["state"] = json!("isolation_failed");
        // Retain bounded diagnostics separately from an accepted inner report.
        // A failed wrapper never supplies successful execution or counters.
        if let Ok(bytes) = read_bounded(capture, MAX_REPORT) {
            if let Ok(inner) = serde_json::from_slice::<Value>(&bytes) {
                if let Some(reason) = inner["measurement"]["reason"].as_str() {
                    result["untrusted_failure_reason"] =
                        json!(reason.chars().take(300).collect::<String>());
                }
                if let Some(execution) = failure_execution(&inner) {
                    result["untrusted_failure_execution"] = execution;
                }
                if let Some(limit) = options.work_budget {
                    if result["execution"]["wrapper_exit_code"] == work_budget::EXIT_EXCEEDED
                        && requested_options_match(&inner)
                        && valid_budget_stop(&inner, limit)
                        && (inner["work_budget"]["observation"] == "live"
                            || measurement_options_match(&inner["measurement"]))
                    {
                        result["execution"]["state"] = json!("work_budget_exceeded");
                        result["work_budget"] = inner["work_budget"].clone();
                        return Ok(work_budget::EXIT_EXCEEDED);
                    }
                }
            }
        }
        return Ok(1);
    }
    let data = read_bounded(capture, MAX_REPORT)
        .map_err(|_| "inner report missing, unsafe or oversized")?;
    let inner: Value =
        serde_json::from_slice(&data).map_err(|_| "invalid untrusted inner report")?;
    let budget_matches = match options.work_budget {
        None => inner.get("work_budget").is_none(),
        Some(limit) => work_budget::validate_receipt(&inner["work_budget"], limit, false)
            .is_some_and(|p| p.matches_terminal(&inner["measurement"])),
    };
    if valid_inner(&inner)
        && requested_options_match(&inner)
        && measurement_options_match(&inner["measurement"])
        && budget_matches
    {
        if options.work_budget.is_some() {
            result["work_budget"] = inner["work_budget"].clone();
        }
        result["untrusted_inner_report"] = inner;
    } else {
        result["execution"]["state"] = json!("incomplete");
        code = 1;
    }
    let _ = scratch; // Kept outside the guest; never mounted as a directory.
    Ok(code)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn failed_execution_distinguishes_exit_status_from_signal() {
        for (state, pid, code, signal) in [
            ("complete", json!(7), json!(139), Value::Null),
            ("incomplete", json!(7), Value::Null, json!(11)),
            ("launch_failed", Value::Null, Value::Null, Value::Null),
        ] {
            let expected = json!({"state":state,"root_pid":pid,"exit_code":code,"signal":signal});
            let mut inner =
                json!({"execution":expected,"measurement":{"valid":true,"instructions":123}});
            inner["execution"]["unexpected"] = json!("not copied");
            assert_eq!(failure_execution(&inner), Some(expected));
        }
    }

    #[test]
    fn failed_execution_omits_unavailable_or_malformed_status() {
        let valid = json!({"execution":{"state":"incomplete","root_pid":7,
            "exit_code":null,"signal":11}});
        for (field, value) in [
            ("state", json!("unknown")),
            ("state", json!([])),
            ("root_pid", json!(0)),
            ("root_pid", json!(i32::MAX as u64 + 1)),
            ("root_pid", json!(true)),
            ("exit_code", json!(139)), // Cannot report an exit and signal together.
            ("exit_code", json!(256)),
            ("signal", json!("11")),
            ("signal", json!(0)),
            ("signal", json!(65)),
        ] {
            let mut changed = valid.clone();
            changed["execution"][field] = value;
            assert_eq!(failure_execution(&changed), None, "field {field}");
        }
        for field in ["state", "root_pid", "exit_code", "signal"] {
            let mut changed = valid.clone();
            changed["execution"].as_object_mut().unwrap().remove(field);
            assert_eq!(failure_execution(&changed), None, "missing {field}");
        }
        assert_eq!(failure_execution(&json!({})), None);
        assert_eq!(failure_execution(&json!({"execution": []})), None);
    }

    #[test]
    fn sdk_provenance_accepts_the_current_patch_and_rejects_prior_or_changed_inputs() {
        let temporary = tempfile::tempdir().unwrap();
        let sdk = temporary.path();
        let core = sdk.join("lib64/release/libdynamorio.so");
        fs::create_dir_all(core.parent().unwrap()).unwrap();
        fs::write(&core, b"fixture runtime").unwrap();
        let manifest_path = sdk.join(".durante-runtime.json");
        let mut manifest = json!({
            "schema": 1,
            "inputs": {
                "source_commit": "6847bb210bea0ca11d1bf47704383d6a075da490",
                "source_sha256": "e2b7d3f1917ff64e644b81efd96a610a3c622f4857c75593fef5d5e581c231f6",
                "patch_sha256": format!("{:x}", Sha256::digest(include_bytes!(
                    "../toolkit/patches/dynamorio-vfork-lifetime.patch"
                ))),
                "recipe": 1
            },
            "artifacts": {
                "lib64/release/libdynamorio.so": format!("{:x}", Sha256::digest(b"fixture runtime"))
            }
        });
        // Include additional reviewed patch inputs when these branches combine.
        match fs::read(
            Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("toolkit/patches/dynamorio-code-replay.patch"),
        ) {
            Ok(bytes) => {
                manifest["inputs"]["code_replay_patch_sha256"] =
                    json!(format!("{:x}", Sha256::digest(bytes)));
            }
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => panic!("cannot read replay patch fixture: {error}"),
        }
        let publish = |manifest: &Value| {
            fs::write(&manifest_path, serde_json::to_vec(manifest).unwrap()).unwrap();
        };
        publish(&manifest);
        assert!(verify_sdk(sdk).is_ok());

        let current = manifest["inputs"]["patch_sha256"].clone();
        for prior in [
            "4aad57bdf679e18a97836f1472b2a5e2a1a5bf2907ecfa017377bc140d53b646",
            "7b2fbaca84e259aeeafdfc4902ce7a330c48cec51e16804fe74ee3b99ea39f6d",
            "6314414fb19ac17c485558299a0d331185b854d82a48b3aeb90c187cb9ea0f9b",
            "2bf7918ac3f7ce2335a28170018c63cad67fdfc49ef4b34ce5dae1fa5028ac77",
            "b44627a42f4f0174e843158e3b3473cbcae26e489da55582008f043d0665716c",
        ] {
            manifest["inputs"]["patch_sha256"] = json!(prior);
            publish(&manifest);
            assert!(verify_sdk(sdk).is_err());
        }

        manifest["inputs"]["patch_sha256"] = current;
        publish(&manifest);
        fs::write(&core, b"changed runtime").unwrap();
        assert!(verify_sdk(sdk).is_err());
    }

    #[test]
    fn sdk_requires_the_reviewed_code_replay_patch() {
        assert_eq!(
            format!(
                "{:x}",
                Sha256::digest(include_bytes!(
                    "../toolkit/patches/dynamorio-code-replay.patch"
                ))
            ),
            SDK_REPLAY_PATCH_SHA
        );
        let temporary = tempfile::tempdir().unwrap();
        let sdk = temporary.path();
        fs::create_dir_all(sdk.join("lib64/release")).unwrap();
        let core = b"fixture prepared runtime";
        fs::write(sdk.join("lib64/release/libdynamorio.so"), core).unwrap();
        let mut manifest = json!({"schema":1, "inputs":{
            "source_commit":"6847bb210bea0ca11d1bf47704383d6a075da490",
            "source_sha256":"e2b7d3f1917ff64e644b81efd96a610a3c622f4857c75593fef5d5e581c231f6",
            "patch_sha256":format!("{:x}", Sha256::digest(include_bytes!("../toolkit/patches/dynamorio-vfork-lifetime.patch"))),
            "code_replay_patch_sha256":SDK_REPLAY_PATCH_SHA, "recipe":1},
            "artifacts":{"lib64/release/libdynamorio.so":format!("{:x}",Sha256::digest(core))}});
        let marker = sdk.join(".durante-runtime.json");
        fs::write(&marker, serde_json::to_vec(&manifest).unwrap()).unwrap();
        assert!(verify_sdk(sdk).is_ok());
        for unreviewed in [
            Value::Null,
            json!("0".repeat(64)),
            json!("3f4ba63903ba7fa008ef6e31bbff7cb3f6033b153e7131e35f7ab73b254b44d7"),
        ] {
            manifest["inputs"]["code_replay_patch_sha256"] = unreviewed;
            fs::write(&marker, serde_json::to_vec(&manifest).unwrap()).unwrap();
            assert!(verify_sdk(sdk).is_err());
        }
    }

    #[test]
    fn serialized_seccomp_program_preserves_only_reviewed_local_ipc() {
        // Interpret the serialized classic-BPF subset independently of its
        // builder. Real namespace tests also exercise these rules in-kernel.
        let temporary = tempfile::tempdir().unwrap();
        let mut file = policy(&temporary.path().join("policy")).unwrap();
        let mut raw = Vec::new();
        file.read_to_end(&mut raw).unwrap();
        assert_eq!(raw.len() % 8, 0);
        let evaluate = |arch: u32, nr: u32, first: u64, second: u64| {
            let mut data = [0_u8; 64];
            data[..4].copy_from_slice(&nr.to_ne_bytes());
            data[4..8].copy_from_slice(&arch.to_ne_bytes());
            data[16..24].copy_from_slice(&first.to_ne_bytes());
            data[24..32].copy_from_slice(&second.to_ne_bytes());
            let (mut pc, mut accumulator) = (0, 0);
            for _ in 0..=raw.len() / 8 {
                let rule = &raw[pc * 8..pc * 8 + 8];
                let code = u16::from_ne_bytes(rule[..2].try_into().unwrap());
                let k = u32::from_ne_bytes(rule[4..8].try_into().unwrap());
                match code {
                    0x20 => {
                        accumulator =
                            u32::from_ne_bytes(data[k as usize..k as usize + 4].try_into().unwrap())
                    }
                    0x54 => accumulator &= k,
                    0x15 | 0x45 => {
                        let yes = if code == 0x15 {
                            accumulator == k
                        } else {
                            accumulator & k != 0
                        };
                        pc += if yes { rule[2] } else { rule[3] } as usize;
                    }
                    0x06 => return k,
                    _ => panic!("unreviewed BPF opcode"),
                }
                pc += 1;
            }
            panic!("policy does not terminate");
        };
        const ARCH: u32 = 0xc000_003e;
        const ALLOW: u32 = 0x7fff_0000;
        const DENY: u32 = 0x0005_0000 | libc::EPERM as u32;
        for syscall in [
            libc::SYS_read,
            libc::SYS_write,
            libc::SYS_clone,
            libc::SYS_execve,
            libc::SYS_close_range,
        ] {
            assert_eq!(evaluate(ARCH, syscall as u32, 0, 0), ALLOW);
        }
        for kind in [
            libc::SOCK_STREAM,
            libc::SOCK_SEQPACKET | libc::SOCK_CLOEXEC | libc::SOCK_NONBLOCK,
        ] {
            assert_eq!(
                evaluate(
                    ARCH,
                    libc::SYS_socketpair as u32,
                    libc::AF_UNIX as u64,
                    kind as u64
                ),
                ALLOW
            );
        }
        for (domain, kind) in [
            (libc::AF_UNIX, libc::SOCK_DGRAM),
            (libc::AF_INET, libc::SOCK_STREAM),
        ] {
            assert_eq!(
                evaluate(
                    ARCH,
                    libc::SYS_socketpair as u32,
                    domain as u64,
                    kind as u64
                ),
                DENY
            );
        }
        for request in [libc::FIOCLEX, libc::FIONCLEX, libc::FIONREAD, libc::FIONBIO] {
            assert_eq!(evaluate(ARCH, libc::SYS_ioctl as u32, 0, request), ALLOW);
        }
        for request in [0x5412, 0x4004_9409, libc::TCGETS, 0x7fff_dead] {
            assert_eq!(evaluate(ARCH, libc::SYS_ioctl as u32, 0, request), DENY);
        }
        for syscall in [
            libc::SYS_connect,
            libc::SYS_bind,
            libc::SYS_socket,
            libc::SYS_ptrace,
            libc::SYS_process_vm_writev,
            libc::SYS_fallocate,
            libc::SYS_io_submit,
            libc::SYS_ioctl,
            libc::SYS_fsetxattr,
            libc::SYS_fchmod,
            libc::SYS_keyctl,
        ] {
            assert_eq!(evaluate(ARCH, syscall as u32, 0, 0), DENY);
        }
        assert_eq!(evaluate(0x4000_0003, 2, 0, 0), 0x8000_0000);
        assert_eq!(evaluate(ARCH, 0x4000_0027, 0, 0), 0x8000_0000);
    }
    #[test]
    fn resource_profile_rejects_unbounded_or_excessive_controls() {
        assert!(parse_limits("1073741824\n", "64\n", "100000 100000\n").is_ok());
        for (memory, pids, cpu) in [
            ("max", "64", "100000 100000"),
            ("1", "max", "100000 100000"),
            ("1", "64", "max 100000"),
            ("1", "257", "100000 100000"),
            ("1", "64", "900000 100000"),
        ] {
            assert!(parse_limits(memory, pids, cpu).is_err());
        }
    }
    #[test]
    fn workspace_snapshot_rejects_symlinks_and_hardlinks() {
        for link in [false, true] {
            let root = tempfile::tempdir().unwrap();
            let src = root.path().join("source");
            let dst = root.path().join("target");
            fs::create_dir(&src).unwrap();
            fs::create_dir(&dst).unwrap();
            let victim = root.path().join("victim");
            fs::write(&victim, b"outside").unwrap();
            if link {
                fs::hard_link(&victim, src.join("file")).unwrap();
            } else {
                std::os::unix::fs::symlink(&victim, src.join("file")).unwrap();
            }
            assert!(copy_workspace(
                &directory(&src).unwrap(),
                &dst,
                0,
                &mut CopyBudget::default()
            )
            .is_err());
            assert_eq!(fs::read(victim).unwrap(), b"outside");
        }
    }

    #[test]
    fn inner_report_validation_rejects_partial_and_overflowing_sums() {
        let vectors: Value =
            serde_json::from_str(include_str!("../tests/protocol_vectors.json")).unwrap();
        let rows = vectors["cases"][0]["files"]["process-1.jsonl"]
            .as_array()
            .unwrap();
        let mut data = Vec::new();
        for row in rows {
            serde_json::to_writer(&mut data, row).unwrap();
            data.push(b'\n');
        }
        let measurement = durante::collect::collect_bytes(&[(1, &data)], 1);
        let valid = json!({"schema":1,"authority":"diagnostic_only",
            "integrity_verified":false,"measurement_contract":durante::report::measurement_contract(),
            "security":{"counter_integrity":"application_mutable"},
            "execution":{"state":"complete","cleanup_complete":true,"records_cleanup_complete":true},
            "measurement":measurement});
        assert!(valid_inner(&valid));
        let mut unknown = valid.clone();
        unknown["measurement_contract"]["version"] = json!(2);
        assert!(!valid_inner(&unknown));
        unknown["measurement_contract"] = Value::Null;
        assert!(!valid_inner(&unknown));
        let mut wrong = valid.clone();
        wrong["measurement"]["instructions"] = json!(u64::MAX);
        assert!(!valid_inner(&wrong));
        let mut partial = valid.clone();
        partial["execution"]["cleanup_complete"] = json!(false);
        assert!(!valid_inner(&partial));
        let mut unsupported = valid;
        unsupported["measurement"]["unsupported_rep_entries"] = json!(1);
        assert!(!valid_inner(&unsupported));
        unsupported["measurement"]["rep_bytes_enabled"] = json!(true);
        unsupported["measurement"]["processes"][0]["unsupported_rep_entries"] = json!(1);
        unsupported["measurement"]["segments"][0]["unsupported_rep_entries"] = json!(1);
        unsupported["measurement"]["rep_telemetry_status"] = json!("partial");
        assert!(valid_inner(&unsupported));
        for pointer in [
            "/integrity_verified",
            "/measurement/integrity_verified",
            "/measurement_contract/trusted_verdict_eligible",
            "/measurement/measurement_contract/trusted_verdict_eligible",
        ] {
            let mut promoted = unsupported.clone();
            *promoted.pointer_mut(pointer).unwrap() = json!(true);
            assert!(!valid_inner(&promoted));
        }
        unsupported["measurement"]["rep_telemetry_status"] = json!("movs_stos_only");
        assert!(!valid_inner(&unsupported));
    }

    fn inner_rep_breakdown_fixture() -> Value {
        let vectors: Value =
            serde_json::from_str(include_str!("../tests/protocol_vectors.json")).unwrap();
        let rows = vectors["cases"][0]["files"]["process-1.jsonl"]
            .as_array()
            .unwrap();
        let mut first = rows[0].clone();
        first["rep_bytes_enabled"] = json!(true);
        first["rep_breakdown_version"] = json!(1);
        let mut last = rows.last().unwrap().clone();
        last["seq"] = json!(3);
        last["rep_bytes"] = json!(22);
        last["rep_entries"] = json!(5);
        last["rep_movs_bytes"] = json!(17);
        last["rep_stos_bytes"] = json!(5);
        last["rep_movs_entries"] = json!(2);
        last["rep_stos_entries"] = json!(3);
        let mut spawn = first.clone();
        spawn["event"] = json!("spawn");
        spawn["seq"] = json!(2);
        spawn["child_pid"] = json!(2);
        spawn["syscall"] = json!(57);
        spawn["supported"] = json!(true);
        let mut child_start = first.clone();
        child_start["pid"] = json!(2);
        child_start["segment"] = json!("2-1");
        child_start["origin"] = json!("fork");
        child_start["parent_pid"] = json!(1);
        child_start["parent_segment"] = json!("1-1");
        let mut child_end = last.clone();
        child_end["pid"] = json!(2);
        child_end["segment"] = json!("2-1");
        child_end["seq"] = json!(2);
        child_end["rep_bytes"] = json!(8);
        child_end["rep_entries"] = json!(2);
        child_end["rep_movs_bytes"] = json!(3);
        child_end["rep_stos_bytes"] = json!(5);
        child_end["rep_movs_entries"] = json!(1);
        child_end["rep_stos_entries"] = json!(1);
        let encode = |rows: &[Value]| {
            let mut bytes = Vec::new();
            for row in rows {
                serde_json::to_writer(&mut bytes, row).unwrap();
                bytes.push(b'\n');
            }
            bytes
        };
        let root = encode(&[first, spawn, last]);
        let child = encode(&[child_start, child_end]);
        let measurement = durante::collect::collect_bytes(&[(1, &root), (2, &child)], 1);
        assert_eq!(measurement["valid"], true, "{measurement}");
        json!({"schema":1,"authority":"diagnostic_only",
            "integrity_verified":false,"measurement_contract":durante::report::measurement_contract(),
            "security":{"counter_integrity":"application_mutable"},
            "execution":{"state":"complete","cleanup_complete":true,"records_cleanup_complete":true},
            "measurement":measurement})
    }

    #[test]
    fn inner_operand_bytes_reconcile_at_every_level() {
        let mut inner = inner_rep_breakdown_fixture();
        for (level, bytes) in [
            ("/measurement", 24),
            ("/measurement/processes/0", 8),
            ("/measurement/processes/1", 16),
            ("/measurement/segments/0", 8),
            ("/measurement/segments/1", 16),
        ] {
            let row = inner.pointer_mut(level).unwrap();
            let cycles_x16 = 4 * row["instructions"].as_u64().unwrap();
            row["latency_bound"] = json!({"version": 1, "cycles_x16": cycles_x16});
            row["memory_operand_bytes"] = json!({"version": 1, "bytes": bytes});
        }
        assert!(valid_inner(&inner));
        for level in [
            "/measurement",
            "/measurement/processes/0",
            "/measurement/segments/1",
        ] {
            for invalid in [
                json!(null),
                json!({"version": 2, "bytes": 8}),
                json!({"version": 1, "bytes": 9}),
            ] {
                let mut wrong = inner.clone();
                wrong.pointer_mut(level).unwrap()["memory_operand_bytes"] = invalid;
                assert!(!valid_inner(&wrong), "{level}");
            }
            let mut missing = inner.clone();
            missing
                .pointer_mut(level)
                .unwrap()
                .as_object_mut()
                .unwrap()
                .remove("memory_operand_bytes");
            assert!(!valid_inner(&missing), "{level}");
        }
        let mut interrupted = inner.clone();
        for level in [
            "/measurement",
            "/measurement/processes/0",
            "/measurement/segments/0",
        ] {
            interrupted.pointer_mut(level).unwrap()["signals_observed"] = json!(1);
        }
        interrupted["measurement"]["quality"] = json!("signals_observed");
        assert!(!valid_inner(&interrupted));
        let mut overflow = inner;
        overflow["measurement"]["segments"][0]["memory_operand_bytes"]["bytes"] = json!(u64::MAX);
        assert!(!valid_inner(&overflow));
    }

    #[test]
    fn inner_live_budget_stop_cannot_claim_terminal_samples() {
        let mut inner = inner_rep_breakdown_fixture();
        inner["execution"] = json!({"state": "work_budget_exceeded", "root_pid": 1,
            "cleanup_complete": true, "records_cleanup_complete": true,
            "exit_code": null, "signal": libc::SIGKILL, "work_budget_killed_processes": 1,
            "supervisor_reaped_processes": 1});
        inner["work_budget"] = work_budget::Progress::default().receipt(1, "live");
        inner["work_budget"]["instructions"] = json!(2);
        inner["work_budget"]["status"] = json!("exceeded");
        inner["measurement"] = json!({"valid": false, "complete": false});
        assert!(valid_budget_stop(&inner, 1));
        inner["measurement"]["locality"] = json!({"version": 1, "serial_pairs": 1,
            "serial_far": 0, "parallel_pairs": 2, "parallel_far": 1});
        assert!(!valid_budget_stop(&inner, 1));
        inner["measurement"]
            .as_object_mut()
            .unwrap()
            .remove("locality");
        inner["measurement"]["activity"] = inner_activity(1);
        assert!(!valid_budget_stop(&inner, 1));
        inner["measurement"]
            .as_object_mut()
            .unwrap()
            .remove("activity");
        inner["measurement"]["rep_locality"] = inner_rep_locality(0);
        assert!(!valid_budget_stop(&inner, 1));
    }

    const SAMPLE_LEVELS: [(&str, u64); 5] = [
        ("/measurement", 3),
        ("/measurement/processes/0", 1),
        ("/measurement/processes/1", 2),
        ("/measurement/segments/0", 1),
        ("/measurement/segments/1", 2),
    ];
    fn inner_locality_fixture() -> Value {
        let mut inner = inner_rep_breakdown_fixture();
        for (level, n) in SAMPLE_LEVELS {
            inner.pointer_mut(level).unwrap()["locality"] = json!({
                "version": 1, "serial_pairs": n, "serial_far": 0,
                "parallel_pairs": n * 2, "parallel_far": n,
            });
        }
        inner
    }

    #[test]
    fn inner_locality_requires_exact_counts_and_matching_sums_at_every_level() {
        let legacy = inner_rep_breakdown_fixture();
        let inner = inner_locality_fixture();
        assert!(valid_inner(&inner));
        for (level, key) in [
            ("/measurement", "meter_protection"),
            ("", "meter_protection"),
            ("", "meter_protection_requested"),
        ] {
            let mut invalid = inner.clone();
            invalid.pointer_mut(level).unwrap()[key] = if key == "meter_protection_requested" {
                json!(true)
            } else {
                json!({"version": 1})
            };
            assert!(!valid_inner(&invalid));
        }
        for (level, _) in SAMPLE_LEVELS {
            let mut missing = inner.clone();
            missing
                .pointer_mut(level)
                .unwrap()
                .as_object_mut()
                .unwrap()
                .remove("locality");
            assert!(!valid_inner(&missing), "missing {level}");
            let mut mixed = legacy.clone();
            mixed.pointer_mut(level).unwrap()["locality"] =
                inner.pointer(level).unwrap()["locality"].clone();
            assert!(!valid_inner(&mixed), "unexpected {level}");
            for (key, value) in [
                ("version", json!(2)),
                ("serial_pairs", json!(-1)),
                ("serial_far", json!(true)),
                ("parallel_pairs", json!(1.0)),
                ("parallel_far", Value::Null),
                ("extra", json!(0)),
                ("serial_pairs", json!(u64::MAX)),
                ("parallel_far", json!(0)),
            ] {
                let mut wrong = inner.clone();
                wrong.pointer_mut(level).unwrap()["locality"][key] = value;
                assert!(!valid_inner(&wrong), "invalid {level} {key}");
            }
        }
        let mut regrouped = inner.clone();
        regrouped["measurement"]["segments"][0]["locality"]["parallel_far"] = json!(2);
        regrouped["measurement"]["segments"][1]["locality"]["parallel_far"] = json!(1);
        assert!(!valid_inner(&regrouped));
        let mut latency = inner.clone();
        let mut serial = inner.clone();
        let mut parallel = inner.clone();
        for (level, n) in SAMPLE_LEVELS {
            let row = latency.pointer_mut(level).unwrap();
            let cycles_x16 = 4 * row["instructions"].as_u64().unwrap();
            row["latency_bound"] = json!({"version": 1, "cycles_x16": cycles_x16});
            serial.pointer_mut(level).unwrap()["locality"]["serial_far"] = json!(2 * n);
            parallel.pointer_mut(level).unwrap()["locality"]["parallel_far"] = json!(3 * n);
        }
        assert!(!valid_inner(&latency));
        assert!(!valid_inner(&serial));
        assert!(!valid_inner(&parallel));
    }

    fn inner_activity(n: u64) -> Value {
        json!({"version": 1, "blocks": n, "branch_pairs": n, "changes": n,
            "divides": n, "indirect": n, "excess_x4": n, "addresses": n, "regions": n,
            "pressure_x128": n})
    }

    #[test]
    fn inner_activity_requires_locality_exact_objects_and_checked_sums() {
        let mut inner = inner_locality_fixture();
        for (level, n) in SAMPLE_LEVELS {
            inner.pointer_mut(level).unwrap()["activity"] = inner_activity(n);
        }
        assert!(valid_inner(&inner));
        let mut no_locality = inner.clone();
        for (level, _) in SAMPLE_LEVELS {
            no_locality
                .pointer_mut(level)
                .unwrap()
                .as_object_mut()
                .unwrap()
                .remove("locality");
            let mut missing = inner.clone();
            missing
                .pointer_mut(level)
                .unwrap()
                .as_object_mut()
                .unwrap()
                .remove("activity");
            assert!(!valid_inner(&missing), "missing {level}");
            let mut partial = inner.clone();
            partial.pointer_mut(level).unwrap()["activity"]
                .as_object_mut()
                .unwrap()
                .remove("pressure_x128");
            assert!(!valid_inner(&partial), "missing pressure at {level}");
            for (field, value) in [
                ("version", json!(2)),
                ("extra", json!(1)),
                ("periodic_changes", json!(0)),
                ("write_evictions", json!(0)),
                ("load_delay_x4", json!(0)),
                ("overlapped_divides", json!(0)),
                ("bounded_hops", json!(0)),
                ("changes", json!(true)),
                ("addresses", json!(1.0)),
                ("regions", Value::Null),
                ("divides", json!(0)),
                ("pressure_x128", json!(0)),
                ("pressure_x128", json!(false)),
            ] {
                let mut wrong = inner.clone();
                wrong.pointer_mut(level).unwrap()["activity"][field] = value;
                assert!(!valid_inner(&wrong), "{level} {field}");
            }
        }
        assert!(!valid_inner(&no_locality));
        let mut regrouped = inner.clone();
        regrouped["measurement"]["segments"][0]["activity"]["indirect"] = json!(2);
        regrouped["measurement"]["segments"][1]["activity"]["indirect"] = json!(1);
        assert!(!valid_inner(&regrouped));

        // Even arithmetically consistent reports must satisfy the per-block bounds.
        for (field, factor) in [
            ("changes", 2),
            ("branch_pairs", 2),
            ("addresses", 2),
            ("regions", 2),
            ("divides", 4),
            ("indirect", 4),
            ("excess_x4", 128),
            ("pressure_x128", 2049),
        ] {
            let mut wrong = inner.clone();
            for (level, n) in SAMPLE_LEVELS {
                wrong.pointer_mut(level).unwrap()["activity"][field] = json!(n * factor);
            }
            assert!(!valid_inner(&wrong), "{field}");
        }

        // A valid high bound can exceed u64, but the actual sum never may.
        for (field, bound) in [("excess_x4", 127), ("pressure_x128", 2048)] {
            let mut large = inner.clone();
            for (level, n) in SAMPLE_LEVELS {
                let sample = &mut large.pointer_mut(level).unwrap()["activity"];
                if n != 2 {
                    sample["blocks"] = json!(u64::MAX / bound + n);
                    sample[field] = json!(u64::MAX - 2);
                }
            }
            large["measurement"]["activity"][field] = json!(u64::MAX);
            assert!(valid_inner(&large));
            for level in ["/measurement/processes/0", "/measurement/segments/0"] {
                large.pointer_mut(level).unwrap()["activity"][field] = json!(u64::MAX - 1);
            }
            large["measurement"]["activity"][field] = json!(0);
            assert!(!valid_inner(&large));
        }
    }

    #[test]
    fn inner_activity_v2_checks_version_bounds_and_sums_at_every_level() {
        const FIELDS: [&str; 5] = [
            "periodic_changes",
            "write_evictions",
            "load_delay_x4",
            "overlapped_divides",
            "bounded_hops",
        ];
        let mut inner = inner_locality_fixture();
        for (level, n) in SAMPLE_LEVELS {
            let row = inner.pointer_mut(level).unwrap();
            row["activity"] = inner_activity(n);
            row["activity"]["version"] = json!(2);
            for key in FIELDS {
                row["activity"][key] = json!(0);
            }
            row["rep_locality"] = inner_rep_locality(n);
        }
        assert!(valid_inner(&inner));
        for (level, n) in SAMPLE_LEVELS {
            // A zero count makes a version mismatch invisible to numeric sums.
            let mut mixed = inner.clone();
            mixed.pointer_mut(level).unwrap()["activity"] = inner_activity(n);
            assert!(!valid_inner(&mixed), "mixed version at {level}");
            for key in FIELDS {
                let mut missing = inner.clone();
                missing.pointer_mut(level).unwrap()["activity"]
                    .as_object_mut()
                    .unwrap()
                    .remove(key);
                assert!(!valid_inner(&missing), "missing {key} at {level}");
                for value in [json!(false), json!(0.0), json!(-1), json!(1)] {
                    let mut wrong = inner.clone();
                    wrong.pointer_mut(level).unwrap()["activity"][key] = value;
                    assert!(!valid_inner(&wrong), "{level} {key}");
                }
            }
            for (key, value) in [("version", json!(1)), ("extra", json!(0))] {
                let mut wrong = inner.clone();
                wrong.pointer_mut(level).unwrap()["activity"][key] = value;
                assert!(!valid_inner(&wrong), "{level} {key}");
            }
        }
        // Consistent sums must still satisfy each per-block bound.
        for (key, factor) in [
            ("periodic_changes", 2),
            ("write_evictions", 1),
            ("load_delay_x4", 2049),
            ("overlapped_divides", 2),
            ("bounded_hops", 1), // No far serial observations.
        ] {
            let mut excess = inner.clone();
            for (level, n) in SAMPLE_LEVELS {
                excess.pointer_mut(level).unwrap()["activity"][key] = json!(factor * n);
            }
            assert!(!valid_inner(&excess), "{key}");
        }
        // Enough far serial observations cannot cover a block shortfall.
        let mut excess = inner.clone();
        for (level, n) in SAMPLE_LEVELS {
            let row = excess.pointer_mut(level).unwrap();
            row["locality"]["serial_pairs"] = json!(2 * n);
            row["locality"]["serial_far"] = json!(2 * n);
            row["activity"]["bounded_hops"] = json!(2 * n);
        }
        assert!(!valid_inner(&excess));
        for (level, n) in SAMPLE_LEVELS {
            let count = if level == "/measurement" { 2 } else { 1 };
            let row = inner.pointer_mut(level).unwrap();
            row["locality"]["serial_far"] = json!(n);
            let sample = &mut row["activity"];
            sample["blocks"] = json!(2 * n);
            for key in FIELDS {
                sample[key] = json!(count);
            }
        }
        assert!(valid_inner(&inner));
        // Tree totals still cover both hops, but one process has none far.
        let mut misplaced = inner.clone();
        for (level, n) in SAMPLE_LEVELS {
            if n != 2 {
                misplaced.pointer_mut(level).unwrap()["locality"]["serial_far"] = json!(n - 1);
            }
        }
        assert!(!valid_inner(&misplaced));
        for key in FIELDS {
            let mut regrouped = inner.clone();
            regrouped["measurement"]["segments"][0]["activity"][key] = json!(0);
            regrouped["measurement"]["segments"][1]["activity"][key] = json!(2);
            assert!(!valid_inner(&regrouped), "regrouped {key}");
        }
    }

    fn inner_rep_locality(n: u64) -> Value {
        json!({"version": 1, "movs_wide_bytes": n, "movs_stream_bytes": n,
               "stos_wide_bytes": 2 * n, "stos_stream_bytes": n})
    }

    #[test]
    fn inner_rep_locality_requires_exact_objects_bounds_and_per_process_sums() {
        let mut inner = inner_locality_fixture();
        for (level, n) in SAMPLE_LEVELS {
            let row = inner.pointer_mut(level).unwrap();
            row["activity"] = inner_activity(n);
            row["rep_locality"] = inner_rep_locality(n);
        }
        assert!(valid_inner(&inner));
        for (level, _) in SAMPLE_LEVELS {
            let mut missing = inner.clone();
            missing
                .pointer_mut(level)
                .unwrap()
                .as_object_mut()
                .unwrap()
                .remove("rep_locality");
            assert!(!valid_inner(&missing), "missing {level}");
            for (field, value) in [
                ("version", json!(2)),
                ("extra", json!(0)),
                ("movs_wide_bytes", json!(true)),
                ("movs_stream_bytes", json!(-1)),
                ("stos_wide_bytes", json!(1.0)),
                ("stos_stream_bytes", json!(0)),
            ] {
                let mut wrong = inner.clone();
                wrong.pointer_mut(level).unwrap()["rep_locality"][field] = value;
                assert!(!valid_inner(&wrong), "{field} at {level}");
            }
        }
        // The overall sum can be right even when two processes' samples were swapped.
        let mut regrouped = inner.clone();
        regrouped["measurement"]["segments"][0]["rep_locality"] = inner_rep_locality(2);
        regrouped["measurement"]["segments"][1]["rep_locality"] = inner_rep_locality(1);
        assert!(!valid_inner(&regrouped));
        // Keep the sums consistent and overrun just one operation in the second process.
        for (field, factor) in [
            ("movs_wide_bytes", 2),
            ("stos_wide_bytes", 3),
            ("movs_stream_bytes", 2),
            ("stos_stream_bytes", 3),
        ] {
            let mut wrong = inner.clone();
            for (level, n) in SAMPLE_LEVELS {
                wrong.pointer_mut(level).unwrap()["rep_locality"][field] = json!(n * factor);
            }
            assert!(!valid_inner(&wrong), "{field}");
        }
        for field in ["rep_breakdown", "activity"] {
            let mut missing = inner.clone();
            for (level, _) in SAMPLE_LEVELS {
                missing
                    .pointer_mut(level)
                    .unwrap()
                    .as_object_mut()
                    .unwrap()
                    .remove(field);
            }
            assert!(!valid_inner(&missing), "{field}");
        }
        for (level, _) in SAMPLE_LEVELS {
            let row = inner.pointer_mut(level).unwrap();
            row["rep_bytes"] = json!(0);
            row["rep_entries"] = json!(0);
            row["rep_breakdown"] = json!(durante::report::RepBreakdown::default());
            row["rep_locality"] = inner_rep_locality(0);
        }
        assert!(valid_inner(&inner));
        inner["measurement"]["rep_bytes_enabled"] = json!(false);
        inner["measurement"]["rep_telemetry_status"] = json!("disabled");
        assert!(!valid_inner(&inner));
    }

    #[test]
    fn inner_rep_breakdown_requires_consistent_presence_and_typed_objects_at_every_level() {
        let valid = inner_rep_breakdown_fixture();
        assert!(valid_inner(&valid));
        let levels = [
            "/measurement",
            "/measurement/processes/0",
            "/measurement/processes/1",
            "/measurement/segments/0",
            "/measurement/segments/1",
        ];
        let mut legacy = valid.clone();
        for level in levels {
            legacy
                .pointer_mut(level)
                .unwrap()
                .as_object_mut()
                .unwrap()
                .remove("rep_breakdown");
        }
        assert!(valid_inner(&legacy));
        for level in levels {
            let mut mixed = valid.clone();
            mixed
                .pointer_mut(level)
                .unwrap()
                .as_object_mut()
                .unwrap()
                .remove("rep_breakdown");
            assert!(!valid_inner(&mixed), "missing {level}");
            let mut mixed = legacy.clone();
            mixed.pointer_mut(level).unwrap()["rep_breakdown"] =
                valid.pointer(level).unwrap()["rep_breakdown"].clone();
            assert!(!valid_inner(&mixed), "unspecified {level}");
            for malformed in [
                Value::Null,
                json!(true),
                json!([]),
                json!([1, 17, 5, 2, 3]),
                json!({}),
                json!({"version":2,"movs_bytes":0,"stos_bytes":0,"movs_entries":0,"stos_entries":0}),
            ] {
                let mut wrong = valid.clone();
                wrong.pointer_mut(level).unwrap()["rep_breakdown"] = malformed;
                assert!(!valid_inner(&wrong), "malformed {level}");
            }
            for field in [
                "version",
                "movs_bytes",
                "stos_bytes",
                "movs_entries",
                "stos_entries",
            ] {
                for malformed in [json!(true), json!(1.0), json!(-1), Value::Null, json!("1")] {
                    let mut wrong = valid.clone();
                    wrong.pointer_mut(level).unwrap()["rep_breakdown"][field] = malformed;
                    assert!(!valid_inner(&wrong), "invalid {level} {field}");
                }
                let mut missing = valid.clone();
                missing.pointer_mut(level).unwrap()["rep_breakdown"]
                    .as_object_mut()
                    .unwrap()
                    .remove(field);
                assert!(!valid_inner(&missing), "missing {level} {field}");
            }
            let mut extra = valid.clone();
            extra.pointer_mut(level).unwrap()["rep_breakdown"]["extra"] = json!(0);
            assert!(!valid_inner(&extra), "extra {level}");
        }
    }

    #[test]
    fn inner_rep_breakdown_rechecks_component_sums_even_when_old_totals_match() {
        let valid = inner_rep_breakdown_fixture();
        for level in [
            "/measurement",
            "/measurement/processes/0",
            "/measurement/processes/1",
            "/measurement/segments/0",
            "/measurement/segments/1",
        ] {
            let mut wrong = valid.clone();
            let breakdown = &mut wrong.pointer_mut(level).unwrap()["rep_breakdown"];
            let movs = breakdown["movs_bytes"].as_u64().unwrap();
            let stos = breakdown["stos_bytes"].as_u64().unwrap();
            breakdown["movs_bytes"] = json!(movs + 1);
            breakdown["stos_bytes"] = json!(stos - 1);
            assert!(
                !valid_inner(&wrong),
                "same old total hid a changed partition at {level}"
            );

            let mut no_entries = valid.clone();
            let row = no_entries.pointer_mut(level).unwrap();
            row["rep_breakdown"]["movs_entries"] = json!(0);
            row["rep_breakdown"]["stos_entries"] = row["rep_entries"].clone();
            assert!(
                !valid_inner(&no_entries),
                "per-kind bytes lost their entries at {level}"
            );

            let mut overflowing = valid.clone();
            let row = overflowing.pointer_mut(level).unwrap();
            row["rep_breakdown"]["movs_bytes"] = json!(u64::MAX);
            row["rep_breakdown"]["stos_bytes"] = json!(1);
            row["rep_bytes"] = json!(0);
            assert!(!valid_inner(&overflowing), "partition wrapped at {level}");
        }
        // Offset two segment changes so even the tree's per-kind totals stay
        // unchanged. Independent per-process validation must still reject it.
        let mut regrouped = valid;
        regrouped["measurement"]["segments"][0]["rep_breakdown"]["movs_bytes"] = json!(18);
        regrouped["measurement"]["segments"][0]["rep_breakdown"]["stos_bytes"] = json!(4);
        regrouped["measurement"]["segments"][1]["rep_breakdown"]["movs_bytes"] = json!(2);
        regrouped["measurement"]["segments"][1]["rep_breakdown"]["stos_bytes"] = json!(6);
        assert!(!valid_inner(&regrouped));
    }

    #[test]
    fn stdio_rejects_directory_socket_and_proc_capabilities() {
        let temporary = tempfile::tempdir().unwrap();
        let directory = File::open(temporary.path()).unwrap();
        assert!(verify_stdio_fd(directory.as_raw_fd()).is_err());
        let (socket, _peer) = std::os::unix::net::UnixStream::pair().unwrap();
        assert!(verify_stdio_fd(socket.as_raw_fd()).is_err());
        let proc = File::open("/proc/self/status").unwrap();
        assert!(verify_stdio_fd(proc.as_raw_fd()).is_err());
        let null = File::open("/dev/null").unwrap();
        assert!(verify_stdio_fd(null.as_raw_fd()).is_ok());
        let ordinary = File::create(temporary.path().join("ordinary")).unwrap();
        assert!(verify_stdio_fd(ordinary.as_raw_fd()).is_err());
    }

    #[test]
    fn stdio_policy_rejects_anonymous_control_files_and_terminal_devices() {
        for filesystem in [
            0x0904_1934,
            0x5049_4446,
            0x7363_6673,
            0x6462_6720,
            0x7472_6163,
            0x6265_6570,
        ] {
            assert!(!stdio_kind_permitted(libc::S_IFREG, 0, filesystem));
        }
        assert!(!stdio_kind_permitted(
            libc::S_IFCHR,
            libc::makedev(136, 0),
            0x1cd1
        ));
        assert!(stdio_kind_permitted(
            libc::S_IFCHR,
            libc::makedev(1, 3),
            0x0102_1994
        ));
        assert!(stdio_kind_permitted(libc::S_IFIFO, 0, 0x5049_5045));
        assert!(!stdio_kind_permitted(libc::S_IFREG, 0, 0xef53));
        assert!(!stdio_kind_permitted(libc::S_IFIFO, 0, 0xef53));
    }
}
