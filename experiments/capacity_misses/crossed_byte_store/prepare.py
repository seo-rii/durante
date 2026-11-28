"""Combine sealed coin and edit-distance artifacts with fresh inputs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
COIN = "1813085210337bc1a293b957c0ccc13a410f88bc61d3a39d5e69460550044c84"
EDIT = "6398807e87552eedbd35f805aae27932264d0c2f100ffd669547660716b6cbc1"

EDIT_PREPARE_SHA = "6efd956b15be38b7a12b39683eb843b57f25a8d4890a6433a1ab0c53c948e612"


def digest(data):
    return sha256(data).hexdigest()

def input_cases(protocol, original_edit, edit_tools):
    out = {}
    for name, source in protocol["inputs"].items():
        if "base" in source:
            n, base = source["target"], source["base"]
            coins = [base**i for i in range(6)]
            minimum = n//coins[-1] + sum((n//c) % base for c in coins[:-1])
            out[name] = (f"{n} 6\n" + " ".join(map(str, coins)) + "\n", f"{minimum}\n")
        elif name == "et":
            c = original_edit["inputs"]["edit-distance"]["3072"]
            out[name] = (c["stdin"], c["expected_stdout"])
        elif "transpose" in source:
            data, answer = out[source["transpose"]]
            a,b = data.splitlines()
            out[name] = (f"{b}\n{a}\n", answer)
        else:
            a,b = [edit_tools["text"](source[k], source["seed_"+k], source["alphabet"]) for k in ("first","second")]
            out[name] = (f"{a}\n{b}\n", str(edit_tools["bit_distance"](a,b))+"\n")
    return out


def build(coin,edit,edit_prepare,destination):
    if digest(coin.read_bytes()) != COIN or digest(edit.read_bytes()) != EDIT:
        raise ValueError("different source archives")
    if digest(edit_prepare.read_bytes()) != EDIT_PREPARE_SHA:
        raise ValueError("different edit generator or oracle")
    edit_tools = runpy.run_path(str(edit_prepare))
    pack = runpy.run_path(str(HERE.parent/"aonohako_shortest_paths/prepare.py"))["package"]
    proto = json.loads((HERE/"protocol.json").read_bytes())
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp, tarfile.open(coin) as c, tarfile.open(edit) as e:
        root = Path(tmp); (root/"bin").mkdir(); (root/"inputs").mkdir()
        for m in c:
            if not m.name.startswith("dynamorio/") and m.name not in (
                    "guest.sh","guest.py","base_guest.py","reuse_guest.py","probe.so","reuse.so"):
                continue
            path=root/m.name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(c.extractfile(m).read())
            path.chmod(m.mode)
        cp,ep = json.load(c.extractfile("plan.json")),json.load(e.extractfile("plan.json"))
        inputs=input_cases(proto,ep,edit_tools)
        cases={}
        for name,solvers in proto["groups"].items():
            data,answer=(s.encode() for s in inputs[name])
            (root/"inputs"/name).write_bytes(data)
            for key in solvers:
                solver=key.split("-",1)[1]
                binary=(c.extractfile("bin/train-"+solver) if "base" in proto["inputs"][name] else e.extractfile("bin/"+solver)).read()
                path=root/"bin"/key
                path.write_bytes(binary);path.chmod(0o755)
                if subprocess.check_output([path],input=data,timeout=30)!=answer:
                    raise ValueError("wrong answer "+key)
                cases[key]=dict(stdin="inputs/"+name,stdin_sha256=digest(data),expected_sha256=digest(answer),elf_sha256=digest(binary))
        plan=dict(protocol=proto,cases=cases,clients=cp["clients"],source_archives=[COIN,EDIT])
        frozen=(json.dumps(plan,indent=2)+"\n").encode()
        (root/"plan.json").write_bytes(frozen)
        pack(root,destination,HERE/"registration.json")
        (HERE/"frozen.json").write_bytes(frozen)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("coin_archive","edit_overlay","edit_prepare","destination"):
        p.add_argument(arg,type=Path)
    args=p.parse_args()
    build(args.coin_archive,args.edit_overlay,args.edit_prepare,args.destination)
