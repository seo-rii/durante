"""Rebuild the registered transfer archive from the original payload and sealed v13 install."""
import argparse
import gzip
import io
import json
import tarfile
from pathlib import Path

from study import GRAPHS, NEW, SOLVERS, digest, encoded, historical, training_labels

HERE = Path(__file__).resolve().parent
RUNTIME = ('dynamorio/bin64/drrun', 'dynamorio/lib64/release/libdynamorio.so',
           'dynamorio/lib64/release/libdrpreload.so', 'dynamorio/ext/lib64/release/libdrmgr.so', 'lib/libdurante.so')


def prepare(source, native, runtime, lazy_elf, destination):
    files = {}
    with tarfile.open(source) as base:
        plan = json.load(base.extractfile('plan.json'))
        for g in GRAPHS:
            assert tuple(plan['solvers'][g]) == SOLVERS
            files['inputs/' + g] = plan['inputs'][g]['stdin'].encode()
        for s in SOLVERS:
            files['bin/' + s] = base.extractfile('bin/' + s).read()
    files['bin/' + NEW] = lazy_elf.read_bytes()
    assert digest(files['bin/' + NEW]) == '359c478d9402049239c9e728c065090f24c4ce0aa6b90f49259ea2d06d9b023e'
    files['panel.json'] = encoded(dict(expected={g: digest(plan['inputs'][g]['expected_stdout'].encode()) for g in GRAPHS},
                                       training=training_labels(historical(native, 'primary'))))
    for p in RUNTIME:
        files['runtime/' + p] = (runtime / p).read_bytes()
    for p in ('guest.py', 'model.py', 'study.py'):
        files[p] = (HERE / p).read_bytes()
    files['reader.py'] = (HERE.parents[1] / 'collect.py').read_bytes()
    with destination.open('wb') as out, gzip.GzipFile(filename='', fileobj=out, mode='wb', mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode='w') as archive:
            for name, data in sorted(files.items()):
                info = tarfile.TarInfo(name)
                info.mode = 0o755 if name.startswith('bin/') or name.endswith(('/drrun', '/libdynamorio.so')) else 0o644
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
    return dict(archive_sha256=digest(destination.read_bytes()), files=[
        dict(file=name, sha256=digest(data)) for name, data in sorted(files.items())],
        source_aonohako_commit='1e0a9cd07e8f14f3194c86c706ab6a2bb5d79b45',
        aonohako_transfer_payload_sha256=digest(source.read_bytes()),
        native_archives={p: digest((native / (p + '.tar.gz')).read_bytes()) for p in ('primary', 'repeat')},
        durante_v13_source=json.loads((runtime / 'UPSTREAM.json').read_bytes())['commit'],
        lazy_source_sha256=digest((HERE / 'lazy_snapshot.cpp').read_bytes()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'native', 'runtime', 'lazy_elf', 'destination', 'registration'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.registration.write_bytes(encoded(prepare(args.source, args.native, args.runtime, args.lazy_elf, args.destination)))
