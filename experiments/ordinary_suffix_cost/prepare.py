"""Package the paired client builds with the registered edit and coin workloads."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import tarfile

HERE = Path(__file__).resolve().parent

def sha(blob):
    return hashlib.sha256(blob).hexdigest()

def prepare(edit, coin, original, candidate, cli, root, archive, registration, protocol_file=HERE / "protocol.json"):
    protocol = json.loads(protocol_file.read_bytes())
    root.mkdir()
    cases = {}
    for family, source in [('edit', edit), ('coin', coin)]:
        if sha(source.read_bytes()) != protocol[family + '_archive']:
            raise ValueError('unexpected ' + family + ' archive')
        with tarfile.open(source) as src:
            prior = json.load(src.extractfile('plan.json'))
            for name, group in protocol['solvers'].items():
                if group != family:
                    continue
                fixture = prior['cases'][name]
                for rel, member, expected in [('bin/' + name, 'bin/' + name, fixture['elf_sha256']),
                                              ('inputs/' + family, fixture['stdin'], fixture['stdin_sha256'])]:
                    data = src.extractfile(member).read()
                    if sha(data) != expected:
                        raise ValueError('different fixture ' + name)
                    out = root / rel
                    out.parent.mkdir(exist_ok=True)
                    out.write_bytes(data)
                    out.chmod(0o755 if rel.startswith('bin/') else 0o644)
                cases[name] = fixture
            if family == 'edit':
                for entry in src:
                    if entry.name == 'guest.sh' or entry.name.startswith('dynamorio/'):
                        out = root / entry.name
                        out.parent.mkdir(parents=True, exist_ok=True)
                        out.write_bytes(src.extractfile(entry).read())
                        out.chmod(entry.mode)
    for source, name in [(original, 'baseline.so'), (candidate, 'candidate.so'), (cli, 'durante'),
                         (HERE / 'guest.py', 'guest.py')]:
        shutil.copyfile(source, root / name)
        (root / name).chmod(0o755 if name == 'durante' else 0o644)
    rounds = [[pair, size, budget, position] for pair in range(protocol['pairs'])
              for size, budget in [('tiny', 'ample'), ('full', 'ample'), ('full', 'tight')]
              for position in (0, 1)]
    plan = dict(protocol=dict(protocol, rounds=rounds), cases=cases)
    (root / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')
    package = runpy.run_path(str(HERE.parent / 'capacity_misses/aonohako_shortest_paths/prepare.py'))['package']
    package(root, archive, registration)

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('edit','coin','original','candidate','cli','root','archive','registration'):
        p.add_argument(name, type=Path)
    p.add_argument("--protocol-file", type=Path, default=HERE / "protocol.json")
    prepare(**vars(p.parse_args()))
