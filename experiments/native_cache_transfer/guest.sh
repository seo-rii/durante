#!/bin/bash
set -eu
umask 077
cd /trial
test "$(cat /sys/devices/system/cpu/cpu1/topology/thread_siblings_list)" = 1
export PATH=/usr/local/bin:/usr/bin:/bin
mkdir -m 0755 tool
tar -xzf tool.tar.gz -C tool
tar -xf requests.tar
mkdir -m 0700 out
python3 - <<'PY'
from hashlib import sha256
from pathlib import Path
import json,os,platform
def digest(p):
    h=sha256()
    with Path(p).open('rb') as stream:
        while chunk:=stream.read(1<<20):h.update(chunk)
    return h.hexdigest()
p=json.loads(Path('protocol.json').read_bytes())
for name,h in p['payload_sha256'].items(): assert digest(name)==h,name
paths=['tool/usr/bin/valgrind','tool/usr/bin/valgrind.bin','tool/usr/libexec/valgrind/callgrind-amd64-linux','tool/usr/libexec/valgrind/vgpreload_core-amd64-linux.so','tool/usr/libexec/valgrind/default.supp']
assert {n:digest(n) for n in paths}==p['installed']
processor=next(l.split(':')[-1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name'))
assert processor=='AMD EPYC 7B13' and os.sched_getaffinity(0)=={1}
obj=dict(boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),affinity=[1],siblings='1',model=processor,kernel=platform.release(),cpuinfo_sha256=digest('/proc/cpuinfo'),libc_sha256=digest('/usr/lib/x86_64-linux-gnu/libc.so.6'),ld_sha256=digest('/lib64/ld-linux-x86-64.so.2'),tool_sha256={n:digest(n) for n in paths},run_uid=65534,protocol_sha256=digest('protocol.json'))
Path('out/identity.json').write_text(json.dumps(obj,sort_keys=True)+'\n')
PY
test ! -L /tmp
install -d -o 0 -g 0 -m 1777 /tmp
chmod 1777 /tmp
test "$(stat -c %a /tmp)" = 1777
chmod 0755 /trial
chmod -R a+rX /trial/tool /trial/inputs
chmod 0644 /trial/guest_collect.py /trial/preflight.py /trial/protocol.json /trial/references.json
chmod 0755 /trial/smoke
chown -R 65534:65534 /trial/out
cd out
setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs /usr/bin/python3 -B /trial/preflight.py > smoke.json
setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs /usr/bin/python3 -B /trial/guest_collect.py > guest.log 2>&1
tar -cf raw.tar raw
